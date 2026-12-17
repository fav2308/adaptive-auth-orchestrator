"""How a shadow policy's decision differs from the active one (ADR-0029).

Pure: it reads the strings the audit trail stores, so decisions audited before ADR-0029 (no
shadow factor) classify too. The promotion criterion "no divergence toward a more permissive
decision" (ADR-0029) is ``kind == MORE_PERMISSIVE``.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from orchestrator.domain.enums import AssuranceLevel, Outcome
from orchestrator.domain.policy import OutcomeSpec


class DivergenceKind(StrEnum):
    NONE = "none"
    #: Stricter outcome, or ``step_up`` with a higher required assurance.
    STRICTER = "stricter"
    #: Laxer outcome, or ``step_up`` with a lower required assurance.
    MORE_PERMISSIVE = "more_permissive"
    #: Same outcome and assurance, another factor (a SIM change or suspension rules OTP out).
    FACTOR = "factor"
    #: The shadow failed or timed out: nothing to compare.
    ERROR = "error"


#: ``(outcome, required_assurance, selected_factor)``; the assurance as its name
#: (``"high"``, the shadow section) or its number (the decision section).
Triple = tuple[str | None, str | int | None, str | None]


def _level(assurance: str | int | None) -> AssuranceLevel:
    if isinstance(assurance, int):
        return AssuranceLevel(assurance)
    return AssuranceLevel[assurance.upper()] if assurance else AssuranceLevel.NONE


def _spec(outcome: str, assurance: str | int | None) -> OutcomeSpec:
    level = _level(assurance)
    out = Outcome(outcome)
    return OutcomeSpec(
        outcome=out,
        required_assurance=level if out is Outcome.STEP_UP else AssuranceLevel.NONE,
    )


def divergence_kind(
    active: Triple, shadow: Triple, *, compare_factor: bool = True
) -> DivergenceKind:
    """Compare both decisions; ``compare_factor=False`` for shadows audited before ADR-0029.

    A shadow without an outcome (``{"error": ...}``) is ``ERROR``.
    """
    if shadow[0] is None or active[0] is None:
        return DivergenceKind.ERROR
    mine = _spec(shadow[0], shadow[1]).strictness()
    theirs = _spec(active[0], active[1]).strictness()
    if mine > theirs:
        return DivergenceKind.STRICTER
    if mine < theirs:
        return DivergenceKind.MORE_PERMISSIVE
    if compare_factor and shadow[2] != active[2]:
        return DivergenceKind.FACTOR
    return DivergenceKind.NONE


def _field(data: object, key: str) -> Any:
    return data.get(key) if isinstance(data, Mapping) else None


def payload_divergence(payload: Mapping[str, Any]) -> DivergenceKind | None:
    """The divergence kind of a decision's audit payload; ``None`` without a shadow policy."""
    shadow, decision = payload.get("shadow"), payload.get("decision")
    if not isinstance(shadow, Mapping):
        return None
    active: Triple = (
        _field(decision, "outcome"),
        _field(decision, "required_assurance"),
        _field(decision, "selected_factor"),
    )
    mine: Triple = (
        _field(shadow, "outcome"),
        _field(shadow, "required_assurance"),
        _field(shadow, "selected_factor"),
    )
    return divergence_kind(active, mine, compare_factor="selected_factor" in shadow)
