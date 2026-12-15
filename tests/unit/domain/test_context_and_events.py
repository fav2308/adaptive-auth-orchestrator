from decimal import Decimal

import pytest
from pydantic import ValidationError

from orchestrator.domain.enums import UseCase
from tests.factories import make_context, make_event


def test_context_requires_all_consumption_fields() -> None:
    with pytest.raises(ValidationError):
        make_context(cost_center="  ")


def test_context_is_immutable() -> None:
    ctx = make_context()
    with pytest.raises(ValidationError):
        ctx.cost_center = "CC-other"


def test_context_rejects_unknown_use_case() -> None:
    with pytest.raises(ValidationError):
        make_context(use_case="wire_transfer")


def test_login_event_without_value_is_valid() -> None:
    event = make_event()
    assert event.value_brl is None
    assert event.context.use_case is UseCase.LOGIN


def test_pix_requires_value() -> None:
    with pytest.raises(ValidationError, match="value_brl is required"):
        make_event(use_case=UseCase.PIX)


def test_pix_with_value_is_valid() -> None:
    assert make_event(use_case=UseCase.PIX, value_brl=Decimal("150.00")).value_brl == Decimal(
        "150.00"
    )


def test_value_must_be_positive() -> None:
    with pytest.raises(ValidationError, match="positive"):
        make_event(use_case=UseCase.PIX, value_brl=Decimal(0))


def test_event_requires_timezone_aware_timestamp() -> None:
    from datetime import datetime

    with pytest.raises(ValidationError):
        make_event(timestamp=datetime(2026, 12, 15, 12, 0))


def test_event_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        make_event(cpf="000.000.000-00")
