"""Finding decisions in the audit trail, and the row an operator sees for each (ADR-0045).

The filter is a plain value with one meaning for every store: ``matches`` is the reference
the in-memory log uses and the Postgres query mirrors. A row carries no subject or device id.

**Origin (ADR-0052, step 5.8).** A decision comes from the bank app's sensors (``app``), from
its demo panel (``scenario``: SYNTHETIC, excluded from learning), or from a consumer that sent
no app signals (``other``). Read from the audit marker only (``schema_version``, ``source``,
``scenario``); a row never carries an app signal's value.
"""

from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, JsonValue, model_validator

from orchestrator.domain.app_signals import SignalSource, marker_scenario, marker_source
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.primitives import FROZEN

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

Origin = Literal["app", "scenario", "other"]
#: The marker ``source`` of each origin with app signals; ``other`` is anything else.
ORIGIN_SOURCES: dict[Origin, SignalSource] = {
    "app": SignalSource.DEVICE,
    "scenario": SignalSource.SCENARIO,
}


class DecisionQuery(BaseModel):
    """Every field narrows the search; an empty query lists the latest decisions."""

    model_config = FROZEN

    use_case: str | None = None
    outcome: str | None = None
    consumer_id: str | None = None
    cost_center: str | None = None
    reason_code: str | None = None
    min_score: int | None = Field(default=None, ge=0, le=100)
    max_score: int | None = Field(default=None, ge=0, le=100)
    since: AwareDatetime | None = None
    until: AwareDatetime | None = None
    origin: Origin | None = None

    @model_validator(mode="after")
    def _ranges(self) -> "DecisionQuery":
        low, high = self.min_score, self.max_score
        if low is not None and high is not None and low > high:
            raise ValueError("min_score must not exceed max_score")
        if self.since is not None and self.until is not None and self.since >= self.until:
            raise ValueError("since must be before until")
        return self


def _dict(value: JsonValue | None) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _context(entry: AuditEntry) -> dict[str, JsonValue]:
    return _dict(_dict(entry.payload.get("event")).get("context"))


def origin_of(payload: dict[str, JsonValue]) -> Origin:
    """Where a decision's event came from, by its ``app_signals`` audit marker."""
    source = marker_source(payload.get("app_signals"))
    for origin, expected in ORIGIN_SOURCES.items():
        if source is expected:
            return origin
    return "other"


def matches(query: DecisionQuery, entry: AuditEntry) -> bool:
    """Whether a decision entry passes every field of ``query``."""
    context = _context(entry)
    decision = _dict(entry.payload.get("decision"))
    score = _dict(entry.payload.get("assessment")).get("score")
    codes = decision.get("reason_codes")
    checks = (
        query.use_case is None or context.get("use_case") == query.use_case,
        query.consumer_id is None or context.get("consumer_id") == query.consumer_id,
        query.cost_center is None or context.get("cost_center") == query.cost_center,
        query.outcome is None or decision.get("outcome") == query.outcome,
        query.reason_code is None or (isinstance(codes, list) and query.reason_code in codes),
        query.min_score is None or (isinstance(score, int) and score >= query.min_score),
        query.max_score is None or (isinstance(score, int) and score <= query.max_score),
        query.since is None or entry.timestamp >= query.since,
        query.until is None or entry.timestamp < query.until,
        query.origin is None or origin_of(entry.payload) == query.origin,
    )
    return all(checks)


class DecisionRow(BaseModel):
    """One decision in the explorer's list."""

    model_config = FROZEN

    sequence: int
    event_id: str
    decided_at: str
    consumer_id: str
    cost_center: str
    use_case: str
    channel: str
    value_brl: Decimal | None
    outcome: str
    score: int | None
    reason_codes: tuple[str, ...]
    selected_factor: str | None
    policy_version: str | None
    latency_ms: int | None
    #: Billed when the decision was made (enrichment); the factor is billed later, if used.
    cost_brl: Decimal | None
    degraded: bool
    shadow_diverges: bool | None
    #: ``app_signals.source`` of the audit marker (``device`` or ``scenario``); ``None``: the
    #: consumer sent no app signals.
    app_source: SignalSource | None = None
    #: Demo scenario id when ``app_source`` is ``scenario``: the dashboard shows "DEMO".
    app_scenario: str | None = None


def row(entry: AuditEntry) -> DecisionRow:
    payload = entry.payload
    event = _dict(payload.get("event"))
    context = _context(entry)
    decision = _dict(payload.get("decision"))
    assessment = _dict(payload.get("assessment"))
    providers = _dict(assessment.get("signals_snapshot")).get("providers")
    shadow = _dict(payload.get("shadow"))
    cost = _dict(payload.get("cost_estimate")).get("enrichment_cost_brl")
    value = event.get("value_brl")
    score = assessment.get("score")
    latency = payload.get("latency_ms")
    codes = decision.get("reason_codes")
    diverges = shadow.get("diverges")

    def text(value: JsonValue | None) -> str:
        return value if isinstance(value, str) else ""

    return DecisionRow(
        sequence=entry.sequence,
        event_id=str(entry.event_id),
        decided_at=entry.timestamp.isoformat(),
        consumer_id=text(context.get("consumer_id")),
        cost_center=text(context.get("cost_center")),
        use_case=text(context.get("use_case")),
        channel=text(event.get("channel")),
        value_brl=Decimal(value) if isinstance(value, str) else None,
        outcome=text(decision.get("outcome")),
        score=score if isinstance(score, int) and not isinstance(score, bool) else None,
        reason_codes=tuple(c for c in codes if isinstance(c, str))
        if isinstance(codes, list)
        else (),
        selected_factor=text(decision.get("selected_factor")) or None,
        policy_version=text(decision.get("policy_version")) or None,
        latency_ms=latency if isinstance(latency, int) and not isinstance(latency, bool) else None,
        cost_brl=Decimal(cost) if isinstance(cost, str) else None,
        degraded=isinstance(providers, list)
        and any(_dict(p).get("status") != "ok" for p in providers),
        shadow_diverges=diverges if isinstance(diverges, bool) else None,
        app_source=marker_source(payload.get("app_signals")),
        app_scenario=marker_scenario(payload.get("app_signals")),
    )


class DecisionPage(BaseModel):
    """Most recent first. Pass ``next_before`` back as ``before`` for the next page."""

    model_config = FROZEN

    items: tuple[DecisionRow, ...]
    limit: int
    next_before: int | None
