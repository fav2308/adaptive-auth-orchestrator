from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from orchestrator.domain.cost import CostEvent
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, CostCategory, FactorType, Outcome
from tests.factories import EVENT_ID, FIXED_NOW, make_context


def _decision(**overrides: Any) -> Decision:
    data: dict[str, Any] = {
        "event_id": EVENT_ID,
        "outcome": Outcome.ALLOW,
        "required_assurance": AssuranceLevel.NONE,
        "policy_version": "policy-v1",
    }
    data.update(overrides)
    return Decision(**data)


def test_allow_without_factor() -> None:
    assert _decision().selected_factor is None


def test_step_up_with_factor() -> None:
    decision = _decision(
        outcome=Outcome.STEP_UP,
        required_assurance=AssuranceLevel.SUBSTANTIAL,
        selected_factor=FactorType.OTP_WHATSAPP,
    )
    assert decision.selected_factor is FactorType.OTP_WHATSAPP


def test_step_up_requires_factor() -> None:
    with pytest.raises(ValidationError, match="requires a selected_factor"):
        _decision(outcome=Outcome.STEP_UP, required_assurance=AssuranceLevel.LOW)


def test_step_up_requires_assurance_above_none() -> None:
    with pytest.raises(ValidationError, match="above NONE"):
        _decision(outcome=Outcome.STEP_UP, selected_factor=FactorType.OTP_SMS)


@pytest.mark.parametrize("outcome", [Outcome.ALLOW, Outcome.DENY, Outcome.MANUAL_REVIEW])
def test_factor_only_valid_for_step_up(outcome: Outcome) -> None:
    with pytest.raises(ValidationError, match="only valid for step_up"):
        _decision(outcome=outcome, selected_factor=FactorType.OTP_SMS)


def _cost(**overrides: Any) -> CostEvent:
    data: dict[str, Any] = {
        "cost_event_id": UUID("00000000-0000-4000-8000-0000000000c1"),
        "context": make_context(),
        "category": CostCategory.ENRICHMENT,
        "item": "device_lookup",
        "provider": "device-sim",
        "unit_cost_brl": Decimal("0.0800"),
        "cost_brl": Decimal("0.0800"),
        "price_version": "prices-2026-12",
        "triggered_by_event_id": EVENT_ID,
        "timestamp": FIXED_NOW,
    }
    data.update(overrides)
    return CostEvent(**data)


def test_cost_event_keeps_frozen_price_and_attribution() -> None:
    event = _cost()
    assert event.context.cost_center == "CC-4120"
    assert event.price_version == "prices-2026-12"
    with pytest.raises(ValidationError):
        event.cost_brl = Decimal(0)


def test_cost_must_equal_unit_price_times_quantity() -> None:
    assert _cost(quantity=3, cost_brl=Decimal("0.2400")).cost_brl == Decimal("0.24")
    with pytest.raises(ValidationError, match="unit_cost_brl x quantity"):
        _cost(quantity=2, cost_brl=Decimal("0.0800"))


def test_cost_rejects_float() -> None:
    with pytest.raises(ValidationError, match="never float"):
        _cost(unit_cost_brl=0.08)
