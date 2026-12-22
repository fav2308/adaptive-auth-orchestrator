"""The trace of one decision, step by step, read back from the audit trail (ADR-0045).

Pure: it only reshapes what the decision already recorded (its audit payload and the cost
events it triggered). Nothing is recomputed and nothing here can change a decision. Stage
times exist only for decisions recorded with ``timings_ms``; older ones show provider
latencies and the total alone. No subject or device identifier is ever copied out.
"""

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, JsonValue

from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import AssuranceLevel
from orchestrator.domain.primitives import FROZEN

Stage = Literal["enrichment", "scoring", "policy", "rules", "shadow"]
STAGES: tuple[Stage, ...] = ("enrichment", "scoring", "policy", "rules", "shadow")

ZERO = Decimal("0.0000")

#: Audit sections written by the rules stage (ADR-0026 to ADR-0032), in the order they run.
RULE_SECTIONS: tuple[str, ...] = (
    "face_instead_of_review",
    "face_enrollment",
    "face_onboarding",
    "pix_limit",
    "otp_suspended",
    "sim_check",
    "bureau_selfie",
)

#: Facts of a rule section that are safe and useful to show; anything else stays in the audit.
_RULE_FACTS: dict[str, tuple[str, ...]] = {
    "face_instead_of_review": ("applied",),
    "face_enrollment": ("enrolled",),
    "face_onboarding": ("new_account", "enrolled", "inconsistent"),
    "pix_limit": ("window_hours", "window_total_brl", "limit_brl", "reason"),
    "otp_suspended": ("suspended",),
    "sim_check": ("days_since_change", "max_days", "excluded_factors"),
    "bureau_selfie": ("offered",),
}


class CostItem(BaseModel):
    """One billed call, as frozen in the cost ledger."""

    model_config = FROZEN

    category: str
    item: str
    provider: str
    cost_brl: Decimal
    price_version: str


class TraceStep(BaseModel):
    model_config = FROZEN

    name: str
    status: str
    latency_ms: float | None = None
    cost_brl: Decimal = ZERO
    costs: tuple[CostItem, ...] = ()
    reason_codes: tuple[str, ...] = ()
    facts: dict[str, JsonValue] = Field(default_factory=dict)


class TraceStage(BaseModel):
    model_config = FROZEN

    stage: Stage
    #: Wall time of the stage; None for decisions recorded before ADR-0045.
    latency_ms: float | None
    cost_brl: Decimal
    steps: tuple[TraceStep, ...]


class DecisionTrace(BaseModel):
    model_config = FROZEN

    event_id: str
    decided_at: str
    consumer_id: str
    cost_center: str
    business_unit: str
    use_case: str
    channel: str
    value_brl: Decimal | None
    outcome: str
    required_assurance: str
    selected_factor: str | None
    reason_codes: tuple[str, ...]
    score: int
    degraded: bool
    policy_version: str
    scorer_version: str
    #: Total time of the decision as recorded; ``measured_ms`` is the sum of the stages.
    latency_ms: int | None
    measured_ms: float | None
    #: Billed by this decision (enrichment and carrier checks); the factor is an estimate.
    cost_brl: Decimal
    estimated_factor_cost_brl: Decimal
    stages: tuple[TraceStage, ...]
    #: Costs of the event that no step claims (kept visible, never dropped).
    other_costs: tuple[CostItem, ...] = ()
    #: Demo scenario of the app signals (ADR-0052 §3): the dashboard shows "DEMO" (5.8).
    #: ``None`` for a real event, an event without app signals, or an older decision.
    app_scenario: str | None = None


def _dict(value: JsonValue | None) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def _str(value: JsonValue | None, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _codes(value: JsonValue | None) -> tuple[str, ...]:
    return tuple(v for v in value if isinstance(v, str)) if isinstance(value, list) else ()


def _float(value: JsonValue | None) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _assurance(value: JsonValue | None) -> str:
    """The level's name: the audit stores the decision's as a number, the policy's as a name."""
    if isinstance(value, int) and not isinstance(value, bool):
        try:
            return AssuranceLevel(value).name.lower()
        except ValueError:
            return str(value)
    return _str(value)


def _money(value: JsonValue | None) -> Decimal | None:
    return Decimal(value) if isinstance(value, str) else None


class _Costs:
    """Cost events handed to the steps that made them; the rest stays in ``left``."""

    def __init__(self, events: Iterable[CostEvent]) -> None:
        self.left = [
            CostItem(
                category=e.category.value,
                item=e.item,
                provider=e.provider,
                cost_brl=e.cost_brl,
                price_version=e.price_version,
            )
            for e in events
        ]

    def take(self, provider: str, categories: tuple[str, ...]) -> tuple[CostItem, ...]:
        taken = [c for c in self.left if c.provider == provider and c.category in categories]
        self.left = [c for c in self.left if c not in taken]
        return tuple(taken)


def _step(
    name: str,
    status: str,
    *,
    latency_ms: float | None = None,
    costs: Sequence[CostItem] = (),
    reason_codes: tuple[str, ...] = (),
    facts: Mapping[str, JsonValue] | None = None,
) -> TraceStep:
    return TraceStep(
        name=name,
        status=status,
        latency_ms=latency_ms,
        cost_brl=sum((c.cost_brl for c in costs), ZERO),
        costs=tuple(costs),
        reason_codes=reason_codes,
        facts=dict(facts or {}),
    )


def _rule_step(name: str, section: dict[str, JsonValue], costs: _Costs) -> TraceStep:
    provider = _str(section.get("provider"))
    facts = {k: section[k] for k in _RULE_FACTS.get(name, ()) if k in section}
    if name == "pix_limit":
        status = "held" if section.get("reason") else "within_limit"
    elif "status" in section:
        status = _str(section.get("status"), "ok")
    elif name == "otp_suspended":
        status = "applied"
    else:
        status = "applied" if any(v is True for v in facts.values()) else "checked"
    return _step(
        name,
        status,
        latency_ms=_float(section.get("latency_ms")),
        costs=costs.take(provider, ("enrichment", "factor")) if provider else (),
        facts=facts,
    )


def _rules(payload: dict[str, JsonValue], costs: _Costs) -> list[TraceStep]:
    steps: list[TraceStep] = []
    for name in RULE_SECTIONS:
        section = payload.get(name)
        if section is None:
            continue
        if isinstance(section, bool):  # otp_suspended is a plain flag
            section = {"suspended": section}
        steps.append(_rule_step(name, _dict(section), costs))
    decision = _dict(payload.get("decision"))
    choice = _dict(payload.get("factor_choice"))
    factor = _str(decision.get("selected_factor")) or None
    estimate = _dict(payload.get("cost_estimate"))
    steps.append(
        _step(
            "factor",
            factor or "none",
            reason_codes=_codes(decision.get("reason_codes")),
            facts={
                "selected_factor": factor,
                "unit_cost_brl": choice.get("unit_cost_brl"),
                "estimated_cost_brl": estimate.get("estimated_factor_cost_brl"),
                "basis": estimate.get("factor_estimate_basis"),
            },
        )
    )
    return steps


def _shadow(payload: dict[str, JsonValue]) -> list[TraceStep]:
    steps: list[TraceStep] = []
    policy = payload.get("shadow")
    if isinstance(policy, dict):
        error = policy.get("error")
        steps.append(
            _step(
                _str(policy.get("policy_version"), "shadow"),
                "error" if error else ("diverges" if policy.get("diverges") else "agrees"),
                reason_codes=_codes(policy.get("reason_codes")),
                facts={
                    "outcome": policy.get("outcome"),
                    "selected_factor": policy.get("selected_factor"),
                    "divergence": policy.get("divergence"),
                    "error": error,
                },
            )
        )
    scorer = payload.get("shadow_score")
    if isinstance(scorer, dict):
        error = scorer.get("error")
        steps.append(
            _step(
                _str(scorer.get("scorer_version"), "shadow-score"),
                "error" if error else ("diverges" if scorer.get("diverges") else "agrees"),
                reason_codes=_codes(scorer.get("reason_codes")),
                facts={
                    "score": scorer.get("score"),
                    "outcome": scorer.get("outcome"),
                    "error": error,
                },
            )
        )
    return steps


def build_trace(
    payload: Mapping[str, JsonValue], decided_at: str, cost_events: Iterable[CostEvent]
) -> DecisionTrace:
    """Reshape a decision's audit ``payload`` and its cost events into stages and steps."""
    data = dict(payload)
    event = _dict(data.get("event"))
    context = _dict(event.get("context"))
    assessment = _dict(data.get("assessment"))
    policy_result = _dict(data.get("policy_result"))
    decision = _dict(data.get("decision"))
    signals = _dict(assessment.get("signals_snapshot"))
    timings = _dict(data.get("timings_ms"))
    costs = _Costs(cost_events)

    providers = [_dict(p) for p in signals.get("providers", []) or []]  # type: ignore[union-attr]
    enrichment = [
        _step(
            _str(p.get("provider"), "provider"),
            _str(p.get("status"), "ok"),
            latency_ms=_float(p.get("latency_ms")),
            costs=costs.take(_str(p.get("provider")), ("enrichment",)),
        )
        for p in providers
    ]
    scoring = [
        _step(
            _str(assessment.get("scorer_version")),
            "degraded" if any(p.get("status") != "ok" for p in providers) else "ok",
            reason_codes=_codes(assessment.get("reason_codes")),
            facts={"score": assessment.get("score"), "confidence": assessment.get("confidence")},
        )
    ]
    policy = [
        _step(
            _str(policy_result.get("policy_version")),
            _str(policy_result.get("outcome")),
            reason_codes=_codes(policy_result.get("reason_codes")),
            facts={"required_assurance": _assurance(policy_result.get("required_assurance"))},
        )
    ]
    by_stage: dict[Stage, list[TraceStep]] = {
        "enrichment": enrichment,
        "scoring": scoring,
        "policy": policy,
        "rules": _rules(data, costs),
        "shadow": _shadow(data),
    }
    stages = tuple(
        TraceStage(
            stage=stage,
            latency_ms=_float(timings.get(stage)),
            cost_brl=sum((s.cost_brl for s in by_stage[stage]), ZERO),
            steps=tuple(by_stage[stage]),
        )
        for stage in STAGES
        if by_stage[stage] or stage in timings
    )
    measured = [s.latency_ms for s in stages if s.latency_ms is not None]
    billed = sum((s.cost_brl for s in stages), ZERO) + sum((c.cost_brl for c in costs.left), ZERO)
    estimate = _money(_dict(data.get("cost_estimate")).get("estimated_factor_cost_brl"))
    total = data.get("latency_ms")
    return DecisionTrace(
        event_id=_str(event.get("event_id")),
        decided_at=decided_at,
        consumer_id=_str(context.get("consumer_id")),
        cost_center=_str(context.get("cost_center")),
        business_unit=_str(context.get("business_unit")),
        use_case=_str(context.get("use_case")),
        channel=_str(event.get("channel")),
        value_brl=_money(event.get("value_brl")),
        outcome=_str(decision.get("outcome")),
        required_assurance=_assurance(decision.get("required_assurance")),
        selected_factor=_str(decision.get("selected_factor")) or None,
        reason_codes=_codes(decision.get("reason_codes")),
        score=int(assessment.get("score", 0) or 0),  # type: ignore[arg-type]
        degraded=any(p.get("status") != "ok" for p in providers),
        policy_version=_str(decision.get("policy_version")),
        scorer_version=_str(assessment.get("scorer_version")),
        latency_ms=total if isinstance(total, int) and not isinstance(total, bool) else None,
        measured_ms=round(sum(measured), 3) if timings else None,
        cost_brl=billed,
        estimated_factor_cost_brl=estimate if estimate is not None else ZERO,
        stages=stages,
        other_costs=tuple(costs.left),
        app_scenario=_scenario(_dict(data.get("app_signals"))),
    )


def _scenario(app_signals: dict[str, JsonValue]) -> str | None:
    if app_signals.get("source") != "scenario":
        return None
    return _str(app_signals.get("scenario")) or None
