"""Money: ``Decimal`` in BRL, never float. Pure."""

import re
from decimal import Decimal
from typing import Annotated

from pydantic import BeforeValidator, Field, PlainSerializer, WithJsonSchema

CENTS = Decimal("0.01")
#: What the app sends: a decimal string with at most 2 decimals, no sign, no exponent.
AMOUNT_PATTERN = r"^\d{1,10}(\.\d{1,2})?$"


def _reject_float(value: object) -> object:
    """Only a decimal string (or a ``Decimal`` in code): never a JSON number, no exponent."""
    if isinstance(value, Decimal):
        return value
    if not isinstance(value, str) or re.fullmatch(AMOUNT_PATTERN, value) is None:
        msg = "money must be a decimal string like 150.00, never a JSON number"
        raise ValueError(msg)
    return value


#: A positive amount with at most 2 decimals, sent and answered as a string ("150.00").
Amount = Annotated[
    Decimal,
    BeforeValidator(_reject_float),
    Field(gt=Decimal(0), max_digits=12, decimal_places=2),
    PlainSerializer(lambda v: f"{v.quantize(CENTS)}", return_type=str),
    WithJsonSchema({"type": "string", "pattern": AMOUNT_PATTERN, "examples": ["150.00"]}),
]

#: Any balance or ledger amount (signed), answered as a string.
Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v.quantize(CENTS)}", return_type=str)]


def brl(value: str | int | Decimal) -> Decimal:
    _reject_float(value)
    return Decimal(value).quantize(CENTS)
