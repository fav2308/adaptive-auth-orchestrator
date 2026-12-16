"""From a policy result to the final decision: factor selection and fail-safe (FR-5, rule 7).

Pure, so the online decision service and the offline backtest (ADR-0017) finalize the same way.
"""

from collections.abc import Mapping
from decimal import Decimal

from orchestrator.domain.challenge import FAIL_SAFE_OUTCOME
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.factors import (
    FactorChoice,
    FactorSpec,
    NoEligibleFactorError,
    select_factor,
)
from orchestrator.domain.policy import PolicyResult
from orchestrator.domain.risk import RiskAssessment


def finalize(
    event: AuthEvent,
    assessment: RiskAssessment,
    result: PolicyResult,
    catalog: tuple[FactorSpec, ...],
    unit_costs: Mapping[FactorType, Decimal],
    *,
    excluded: frozenset[FactorType] = frozenset(),
    extra_reasons: tuple[str, ...] = (),
) -> tuple[Decision, FactorChoice | None]:
    """The decision, and the chosen factor for a ``step_up``.

    ``excluded`` factors are never chosen (e.g. OTP after a recent SIM change, ADR-0026), and
    ``extra_reasons`` say why. Without an eligible factor, a ``step_up`` falls back to the use
    case's fail-safe outcome (never ``allow``) with ``NO_ELIGIBLE_FACTOR``.
    """
    reasons = (*assessment.reason_codes, *result.reason_codes, *extra_reasons)
    outcome = result.outcome
    required = result.required_assurance
    factor: FactorType | None = None
    choice: FactorChoice | None = None

    if outcome is Outcome.STEP_UP:
        try:
            choice = select_factor(required, catalog, unit_costs, unavailable=excluded)
            factor = choice.spec.factor
        except NoEligibleFactorError:
            outcome = FAIL_SAFE_OUTCOME[event.context.use_case]
            required = AssuranceLevel.NONE
            reasons = (*reasons, "NO_ELIGIBLE_FACTOR")

    decision = Decision(
        event_id=event.event_id,
        outcome=outcome,
        required_assurance=required,
        selected_factor=factor,
        policy_version=result.policy_version,
        reason_codes=reasons,
    )
    return decision, choice
