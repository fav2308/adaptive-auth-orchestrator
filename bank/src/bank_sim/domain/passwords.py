"""The 4-digit app password (design ONB-09, Q-O4). Pure."""

import itertools
import re

_FOUR_DIGITS = re.compile(r"^\d{4}$")


class WeakPasswordError(ValueError):
    """The password breaks a rule; the message never repeats it."""


def check_new_password(password: str) -> None:
    """Exactly 4 digits, not one repeated digit (1111), not a run (1234, 4321)."""
    if not _FOUR_DIGITS.match(password):
        msg = "the password must be exactly 4 digits"
        raise WeakPasswordError(msg)
    digits = [int(c) for c in password]
    if len(set(digits)) == 1:
        msg = "the password must not repeat one digit"
        raise WeakPasswordError(msg)
    steps = {b - a for a, b in itertools.pairwise(digits)}
    if steps in ({1}, {-1}):
        msg = "the password must not be a sequence"
        raise WeakPasswordError(msg)
