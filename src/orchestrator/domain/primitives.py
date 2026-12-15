"""Shared annotated types (money, identifiers, timestamps)."""

from decimal import Decimal
from typing import Annotated

from pydantic import BeforeValidator, ConfigDict, Field, StringConstraints

#: Base config for every domain model: immutable and strict about unknown fields.
FROZEN = ConfigDict(frozen=True, extra="forbid")


def _reject_float(value: object) -> object:
    """Money must never pass through float (CLAUDE.md: money is Decimal in BRL)."""
    if isinstance(value, bool | float):
        msg = "money must be a Decimal, int or numeric string, never float or bool"
        raise ValueError(msg)
    return value


#: Amount in BRL, mirrors Postgres NUMERIC(12,4). Non-negative.
BRL = Annotated[
    Decimal,
    BeforeValidator(_reject_float),
    Field(ge=Decimal(0), max_digits=12, decimal_places=4),
]

#: Opaque identifier (consumer, cost center, business unit, subject, device...).
Identifier = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
]

#: Machine-readable reason code, e.g. ``DEVICE_EMULATOR``.
ReasonCode = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{1,63}$")]

#: Version label of a versioned artifact (policy, scorer, price catalog).
VersionLabel = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=32),
]

#: Probability-like value in [0, 1]. Not money, so float is acceptable.
UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]


def brl(value: str | int | Decimal) -> Decimal:
    """Build a BRL amount quantized to 4 decimal places. Floats are rejected."""
    _reject_float(value)
    return Decimal(value).quantize(Decimal("0.0001"))
