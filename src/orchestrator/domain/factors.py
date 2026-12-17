"""Factor catalog and cost-aware factor selection (FR-5).

Among the factors that meet the required assurance and are available, pick the one with the
lowest *expected cost per successful authentication* (``unit_cost / success_rate``). Ties go
to lower friction, then higher success rate, then the name, so the choice is deterministic.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal

from pydantic import BaseModel, Field

from orchestrator.domain.enums import AssuranceLevel, FactorType
from orchestrator.domain.primitives import BRL, FROZEN, Identifier, UnitInterval


class FactorSpec(BaseModel):
    model_config = FROZEN

    factor: FactorType
    assurance: AssuranceLevel
    provider: Identifier
    friction: int = Field(ge=0, le=5, description="0 = invisible, 5 = very high")
    expected_success_rate: UnitInterval = Field(gt=0.0)


class FactorChoice(BaseModel):
    model_config = FROZEN

    spec: FactorSpec
    unit_cost_brl: BRL
    expected_cost_brl: BRL


class NoEligibleFactorError(LookupError):
    """No available factor meets the required assurance. Callers must fail safe."""


#: SYNTHETIC catalog (assurance, friction and success rates are placeholders).
FACTOR_CATALOG_V1: tuple[FactorSpec, ...] = (
    FactorSpec(
        factor=FactorType.PASSIVE,
        assurance=AssuranceLevel.NONE,
        provider="orchestrator",
        friction=0,
        expected_success_rate=1.0,
    ),
    FactorSpec(
        factor=FactorType.TRANSACTIONAL_PASSWORD,
        assurance=AssuranceLevel.LOW,
        provider="orchestrator",
        friction=1,
        expected_success_rate=0.98,
    ),
    FactorSpec(
        factor=FactorType.OTP_WHATSAPP,
        assurance=AssuranceLevel.SUBSTANTIAL,
        provider="otp-sim",
        friction=2,
        expected_success_rate=0.95,
    ),
    FactorSpec(
        factor=FactorType.OTP_SMS,
        assurance=AssuranceLevel.SUBSTANTIAL,
        provider="otp-sim",
        friction=2,
        expected_success_rate=0.93,
    ),
    FactorSpec(
        factor=FactorType.FACE_BIOMETRICS,
        assurance=AssuranceLevel.HIGH,
        provider="biometrics-sim",
        friction=3,
        expected_success_rate=0.90,
    ),
)

#: The bureau selfie (ADR-0031). Kept out of the catalog: it is offered only to a customer
#: without an enrolled face, never chosen by cost. SYNTHETIC friction and success rate.
FACE_BUREAU_SPEC = FactorSpec(
    factor=FactorType.FACE_BUREAU,
    assurance=AssuranceLevel.HIGH,
    provider="face-bureau-sim",
    friction=3,
    expected_success_rate=0.97,
)

_CENT_FRACTION = Decimal("0.0001")


def priced_choice(spec: FactorSpec, unit_cost_brl: Decimal) -> FactorChoice:
    """``spec`` at ``unit_cost_brl``, with its expected cost per successful authentication."""
    expected = (unit_cost_brl / Decimal(str(spec.expected_success_rate))).quantize(_CENT_FRACTION)
    return FactorChoice(spec=spec, unit_cost_brl=unit_cost_brl, expected_cost_brl=expected)


def select_factor(
    required: AssuranceLevel,
    catalog: Iterable[FactorSpec],
    unit_costs: Mapping[FactorType, Decimal],
    unavailable: frozenset[FactorType] = frozenset(),
) -> FactorChoice:
    """Choose the cheapest eligible factor for a step-up. Pure and deterministic.

    ``unit_costs`` must price every eligible factor: an unpriced factor is an error, never free.
    """
    if required is AssuranceLevel.NONE:
        msg = "factor selection is only for step_up (required assurance above NONE)"
        raise ValueError(msg)

    choices: list[FactorChoice] = []
    for spec in catalog:
        if spec.assurance < required or spec.factor in unavailable:
            continue
        if spec.factor not in unit_costs:
            msg = f"no unit cost for eligible factor {spec.factor}"
            raise LookupError(msg)
        choices.append(priced_choice(spec, unit_costs[spec.factor]))

    if not choices:
        msg = f"no available factor meets assurance {required.name}"
        raise NoEligibleFactorError(msg)

    return min(
        choices,
        key=lambda c: (
            c.expected_cost_brl,
            c.spec.friction,
            -c.spec.expected_success_rate,
            c.spec.factor.value,
        ),
    )
