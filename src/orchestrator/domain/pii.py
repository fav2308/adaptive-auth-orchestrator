"""Masking of personal data before any LLM call (CLAUDE.md rule 9, LGPD, ADR-0018).

``MaskedText`` is the only text type an LLM request accepts. It is built with :func:`mask`,
which replaces every detected value with a typed placeholder (``[CPF_1]``, ``[EMAIL_2]``...),
and it re-checks on construction that no detectable value is left, so a ``MaskedText`` built
by hand from raw text fails.

Detected: CPF, CNPJ, e-mail, card number (Luhn), Brazilian phone, CEP and any run of 11 or more
digits. Names and free-text addresses cannot be detected reliably: callers must pass
pseudonymous, structured data (``subj-...`` ids, reason codes, amounts), never free text
written by a customer.
"""

import re
from collections.abc import Callable

from pydantic import BaseModel, Field, model_validator

from orchestrator.domain.primitives import FROZEN

_EDGE_L = r"(?<![\w@.\-/])"
_EDGE_R = r"(?![\w@\-/]|\.\w)"


def _luhn(digits: str) -> bool:
    total = 0
    for i, char in enumerate(reversed(digits)):
        value = int(char)
        if i % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _is_card(match: str) -> bool:
    digits = re.sub(r"\D", "", match)
    return 13 <= len(digits) <= 19 and _luhn(digits)


#: (kind, pattern, extra check), in the order they are applied.
_DETECTORS: tuple[tuple[str, re.Pattern[str], Callable[[str], bool] | None], ...] = (
    ("EMAIL", re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"), None),
    ("CNPJ", re.compile(_EDGE_L + r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}" + _EDGE_R), None),
    ("CPF", re.compile(_EDGE_L + r"\d{3}\.\d{3}\.\d{3}-\d{2}" + _EDGE_R), None),
    ("CARD", re.compile(_EDGE_L + r"\d(?:[ -]?\d){12,18}" + _EDGE_R), _is_card),
    (
        "PHONE",
        re.compile(r"(?:\+55\s?)?(?:\(\d{2}\)\s?|(?<![\w])\d{2}[\s-])9?\d{4}[\s-]\d{4}" + _EDGE_R),
        None,
    ),
    ("CEP", re.compile(_EDGE_L + r"\d{5}-\d{3}" + _EDGE_R), None),
    ("NUMBER", re.compile(_EDGE_L + r"\d{11,}" + _EDGE_R), None),
)


def _replace_all(text: str, on_found: Callable[[str, str], str]) -> str:
    """Apply the detectors in order; ``on_found(kind, value)`` gives the replacement."""
    for kind, pattern, check in _DETECTORS:

        def replace(
            match: re.Match[str], kind: str = kind, check: Callable[[str], bool] | None = check
        ) -> str:
            value = match.group()
            if check is not None and not check(value):
                return value
            return on_found(kind, value)

        text = pattern.sub(replace, text)
    return text


def find_pii(text: str) -> list[tuple[str, str]]:
    """Every detectable personal value in ``text``, as ``(kind, value)``. Pure."""
    found: list[tuple[str, str]] = []

    def collect(kind: str, value: str) -> str:
        found.append((kind, value))
        return " "

    _replace_all(text, collect)
    return found


class MaskedText(BaseModel):
    """Text that is safe to send to an LLM: no detectable personal data left."""

    model_config = FROZEN

    text: str
    #: How many values of each kind were replaced.
    masked: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _no_personal_data(self) -> "MaskedText":
        kinds = sorted({kind for kind, _ in find_pii(self.text)})
        if kinds:
            msg = f"text still contains personal data ({', '.join(kinds)}): use mask()"
            raise ValueError(msg)
        return self


def mask(text: str) -> MaskedText:
    """Replace personal values with typed placeholders; equal values share a placeholder."""
    numbering: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}

    def placeholder(kind: str, value: str) -> str:
        key = (kind, value)
        if key not in numbering:
            counts[kind] = counts.get(kind, 0) + 1
            numbering[key] = f"[{kind}_{counts[kind]}]"
        return numbering[key]

    text = _replace_all(text, placeholder)
    return MaskedText(text=text, masked=dict(sorted(counts.items())))
