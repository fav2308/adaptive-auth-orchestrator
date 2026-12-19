"""Finding decisions in the audit trail, and the row an operator sees for each (ADR-0045).

The filter is a plain value with one meaning for every store: ``matches`` is the reference
the in-memory log uses and the Postgres query mirrors. A row carries no subject or device id.
"""

from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, Field, JsonValue, model_validator

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.primitives import FROZEN

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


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
    )


class DecisionPage(BaseModel):
    """Most recent first. Pass ``next_before`` back as ``before`` for the next page."""

    model_config = FROZEN

    items: tuple[DecisionRow, ...]
    limit: int
    next_before: int | None
