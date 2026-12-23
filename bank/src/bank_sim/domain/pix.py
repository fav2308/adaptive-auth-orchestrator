"""Pix keys, the SYNTHETIC recipient directory and the customer's Pix limits. Pure."""

import hashlib
import re
from datetime import datetime, time
from decimal import Decimal
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from bank_sim.domain.cpf import is_valid_cpf, mask_cpf
from bank_sim.domain.money import Money

BRASILIA = ZoneInfo("America/Sao_Paulo")
NIGHT_STARTS, NIGHT_ENDS = time(20, 0), time(6, 0)

_PHONE = re.compile(r"^\+55\d{10,11}$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}$")


class KeyType(StrEnum):
    CPF = "cpf"
    PHONE = "phone"
    EMAIL = "email"
    RANDOM = "random"


class InvalidPixKeyError(ValueError):
    """Not a CPF, +55 phone, e-mail or random key. Never repeats the key."""


def key_type(key: str) -> KeyType:
    if key.isdigit() and len(key) == 11:
        if not is_valid_cpf(key):
            raise InvalidPixKeyError("the CPF key has wrong check digits")
        return KeyType.CPF
    if _PHONE.match(key):
        return KeyType.PHONE
    if _EMAIL.match(key):
        return KeyType.EMAIL
    try:
        UUID(key)
    except ValueError:
        raise InvalidPixKeyError("not a CPF, +55 phone, e-mail or random key") from None
    return KeyType.RANDOM


#: SYNTHETIC names of the directory; a key always answers the same one.
_NAMES = (
    "João Silva",
    "Ana Pereira",
    "Carlos Oliveira",
    "Beatriz Lima",
    "Rafael Gomes",
    "Fernanda Rocha",
    "Gustavo Alves",
    "Juliana Martins",
)
SYNTHETIC_BANK = "Banco Exemplo 001"


class Recipient(BaseModel):
    """What the (simulated) DICT shows before the amount: masked, SYNTHETIC."""

    key_type: KeyType
    masked_key: str
    name: str
    masked_document: str
    bank: str


def _mask_key(key: str, kind: KeyType) -> str:
    if kind is KeyType.CPF:
        return mask_cpf(key)
    if kind is KeyType.PHONE:
        return f"{key[:5]}•••••{key[-4:]}"
    if kind is KeyType.EMAIL:
        user, _, domain = key.partition("@")
        return f"{user[:1]}•••@{domain}"
    return f"{key[:4]}•••{key[-4:]}"


def recipient_for(key: str) -> Recipient:
    """The SYNTHETIC recipient of a key (deterministic). Raises ``InvalidPixKeyError``."""
    kind = key_type(key)
    digest = hashlib.sha256(key.encode()).digest()
    first, last = _NAMES[digest[0] % len(_NAMES)].split(" ", 1)
    document = f"{int.from_bytes(digest[1:5], 'big') % 10**11:011d}"
    return Recipient(
        key_type=kind,
        masked_key=_mask_key(key, kind),
        name=f"{first} {last[0]}.",
        masked_document=mask_cpf(document),
        bank=SYNTHETIC_BANK,
    )


class Period(StrEnum):
    DAY = "day"
    NIGHT = "night"


def period_at(at: datetime) -> Period:
    local = at.astimezone(BRASILIA).time()
    return Period.NIGHT if local >= NIGHT_STARTS or local < NIGHT_ENDS else Period.DAY


def local_midnight(at: datetime) -> datetime:
    local = at.astimezone(BRASILIA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


class PeriodLimit(BaseModel):
    per_pix_brl: Money
    per_day_brl: Money


class PixLimits(BaseModel):
    """The customer's own Pix limits (design SEC-20). SYNTHETIC defaults, set by the PM."""

    day: PeriodLimit
    night: PeriodLimit

    def for_period(self, period: Period) -> PeriodLimit:
        return self.day if period is Period.DAY else self.night


class PixLimitExceededError(ValueError):
    """Above the customer's own limit for this period."""


def check_limits(limits: PixLimits, amount: Decimal, spent_today: Decimal, at: datetime) -> None:
    """The limit in force is the one of the Pix's period (Brasília time): the amount against
    ``per_pix``, and today's outgoing total plus the amount against ``per_day``."""
    limit = limits.for_period(period_at(at))
    if amount > limit.per_pix_brl:
        raise PixLimitExceededError("above the per-Pix limit")
    if spent_today + amount > limit.per_day_brl:
        raise PixLimitExceededError("above the daily limit")
