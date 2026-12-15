from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from orchestrator.domain.enums import AssuranceLevel
from orchestrator.domain.primitives import BRL, brl


class _Money(BaseModel):
    amount: BRL


@pytest.mark.parametrize("value", ["10.5", 10, Decimal("0.0001")])
def test_brl_accepts_decimal_int_and_string(value: object) -> None:
    assert isinstance(_Money(amount=value).amount, Decimal)


@pytest.mark.parametrize("value", [10.5, True])
def test_brl_rejects_float_and_bool(value: object) -> None:
    with pytest.raises(ValidationError, match="never float"):
        _Money(amount=value)


@pytest.mark.parametrize("value", ["-1", "0.00001", "123456789.0"])
def test_brl_enforces_numeric_12_4_and_non_negative(value: str) -> None:
    with pytest.raises(ValidationError):
        _Money(amount=value)


def test_brl_helper_quantizes_to_four_places() -> None:
    assert brl("1.5") == Decimal("1.5000")
    assert str(brl(2)) == "2.0000"


def test_brl_helper_rejects_float() -> None:
    with pytest.raises(ValueError, match="never float"):
        brl(0.1)  # type: ignore[arg-type]


def test_assurance_levels_are_ordered() -> None:
    assert AssuranceLevel.NONE < AssuranceLevel.LOW < AssuranceLevel.SUBSTANTIAL
    assert AssuranceLevel.SUBSTANTIAL < AssuranceLevel.HIGH
