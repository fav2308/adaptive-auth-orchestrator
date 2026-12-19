"""CPF rules (ADR-0051): parse, check digits, format and mask. Pure: no I/O, no storage.

A CPF is personal data (LGPD). Only ``mask_cpf`` output may be shown or logged; the digits
themselves are only handled to protect them (``application.identity``).
"""

import re

from orchestrator.domain.errors import DomainError

#: Digits only, or the usual 000.000.000-00 layout; nothing else is accepted.
_SHAPE = re.compile(r"^(\d{3})\.?(\d{3})\.?(\d{3})-?(\d{2})$")


class InvalidCpfError(DomainError):
    """The text is not a valid CPF. The message never repeats the value."""

    code = "INVALID_CUSTOMER_DOCUMENT"

    def __init__(self) -> None:
        super().__init__("customer_document is not a valid CPF")


def _check_digit(digits: str) -> str:
    weight = len(digits) + 1
    total = sum(int(d) * (weight - i) for i, d in enumerate(digits))
    rest = total * 10 % 11
    return "0" if rest == 10 else str(rest)


def check_digits(base: str) -> str:
    """The two check digits of the first nine digits."""
    first = _check_digit(base)
    return first + _check_digit(base + first)


def parse_cpf(text: str) -> str:
    """The 11 digits of a valid CPF, from digits or 000.000.000-00; ``InvalidCpfError`` else.

    A CPF of one repeated digit (000.000.000-00, 111...) passes the check digits but is
    not issued: it is rejected.
    """
    match = _SHAPE.match(text.strip())
    if match is None:
        raise InvalidCpfError
    digits = "".join(match.groups())
    if len(set(digits)) == 1 or check_digits(digits[:9]) != digits[9:]:
        raise InvalidCpfError
    return digits


def is_cpf(text: str) -> bool:
    try:
        parse_cpf(text)
    except InvalidCpfError:
        return False
    return True


def format_cpf(digits: str) -> str:
    return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"


def mask_cpf(digits: str) -> str:
    """The only form shown to people: ***.456.789-** (first three and check digits hidden)."""
    return f"***.{digits[3:6]}.{digits[6:9]}-**"


def synthetic_cpf(seed: int) -> str:
    """A valid, SYNTHETIC CPF made from ``seed`` (demos and tests; never a real person's)."""
    base = f"{(seed * 7919 + 100_000_000) % 1_000_000_000:09d}"
    if len(set(base)) == 1:
        base = f"{(int(base) + 1) % 1_000_000_000:09d}"
    return base + check_digits(base)
