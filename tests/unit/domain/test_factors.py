from decimal import Decimal

import pytest

from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.domain.enums import AssuranceLevel as L
from orchestrator.domain.enums import FactorType as F
from orchestrator.domain.factors import (
    FACTOR_CATALOG_V1,
    FactorSpec,
    NoEligibleFactorError,
    select_factor,
)
from tests.factories import FIXED_NOW

CATALOG = synthetic_price_catalog()
COSTS = {
    spec.factor: CATALOG.price_for(spec.factor, spec.provider, FIXED_NOW).unit_cost_brl
    for spec in FACTOR_CATALOG_V1
}


@pytest.mark.parametrize(
    ("required", "expected"),
    [
        (L.LOW, F.TRANSACTIONAL_PASSWORD),
        (L.SUBSTANTIAL, F.OTP_WHATSAPP),
        (L.HIGH, F.FACE_BIOMETRICS),
    ],
)
def test_cheapest_factor_meeting_assurance(required: L, expected: F) -> None:
    choice = select_factor(required, FACTOR_CATALOG_V1, COSTS)
    assert choice.spec.factor is expected
    assert choice.spec.assurance >= required


def test_expected_cost_accounts_for_success_rate() -> None:
    choice = select_factor(L.SUBSTANTIAL, FACTOR_CATALOG_V1, COSTS)
    assert choice.unit_cost_brl == Decimal("0.05")
    assert choice.expected_cost_brl == Decimal("0.0526")


def test_falls_back_when_cheapest_is_unavailable() -> None:
    choice = select_factor(
        L.SUBSTANTIAL, FACTOR_CATALOG_V1, COSTS, unavailable=frozenset({F.OTP_WHATSAPP})
    )
    assert choice.spec.factor is F.OTP_SMS


def test_stronger_factor_can_satisfy_weaker_requirement() -> None:
    unavailable = frozenset({F.TRANSACTIONAL_PASSWORD, F.OTP_WHATSAPP, F.OTP_SMS})
    choice = select_factor(L.LOW, FACTOR_CATALOG_V1, COSTS, unavailable=unavailable)
    assert choice.spec.factor is F.FACE_BIOMETRICS


def test_no_eligible_factor_raises() -> None:
    with pytest.raises(NoEligibleFactorError):
        select_factor(L.HIGH, FACTOR_CATALOG_V1, COSTS, unavailable=frozenset({F.FACE_BIOMETRICS}))


def test_none_assurance_is_not_a_step_up() -> None:
    with pytest.raises(ValueError, match="only for step_up"):
        select_factor(L.NONE, FACTOR_CATALOG_V1, COSTS)


def test_unpriced_eligible_factor_is_an_error() -> None:
    with pytest.raises(LookupError, match="no unit cost"):
        select_factor(L.HIGH, FACTOR_CATALOG_V1, {})


def test_ties_break_on_friction_then_success_rate() -> None:
    a = FactorSpec(
        factor=F.OTP_SMS, assurance=L.LOW, provider="p", friction=2, expected_success_rate=0.9
    )
    b = FactorSpec(
        factor=F.OTP_WHATSAPP, assurance=L.LOW, provider="p", friction=1, expected_success_rate=0.9
    )
    costs = {F.OTP_SMS: Decimal(0), F.OTP_WHATSAPP: Decimal(0)}
    assert select_factor(L.LOW, (a, b), costs).spec.factor is F.OTP_WHATSAPP
    c = b.model_copy(update={"friction": 2, "expected_success_rate": 0.95})
    assert select_factor(L.LOW, (a, c), costs).spec.factor is F.OTP_WHATSAPP
