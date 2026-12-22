"""SYNTHETIC CPFs. Pure.

The same formula as the orchestrator's ``synthetic_cpf`` (ADR-0051), copied because the
bank never imports the orchestrator. Every CPF the bank knows comes from it; the bank
refuses any other (ADR-0052 §1). Only masked CPFs are shown.
"""


def _check_digit(digits: str) -> str:
    weight = len(digits) + 1
    total = sum(int(d) * (weight - i) for i, d in enumerate(digits))
    rest = total * 10 % 11
    return "0" if rest == 10 else str(rest)


def check_digits(base: str) -> str:
    first = _check_digit(base)
    return first + _check_digit(base + first)


def synthetic_cpf(seed: int) -> str:
    """11 digits of a valid, SYNTHETIC CPF made from ``seed``."""
    base = f"{(seed * 7919 + 100_000_000) % 1_000_000_000:09d}"
    if len(set(base)) == 1:
        base = f"{(int(base) + 1) % 1_000_000_000:09d}"
    return base + check_digits(base)


def is_valid_cpf(digits: str) -> bool:
    return (
        len(digits) == 11
        and digits.isdigit()
        and len(set(digits)) > 1
        and check_digits(digits[:9]) == digits[9:]
    )


def mask_cpf(digits: str) -> str:
    """***.456.789-** (first three and the check digits hidden)."""
    return f"***.{digits[3:6]}.{digits[6:9]}-**"
