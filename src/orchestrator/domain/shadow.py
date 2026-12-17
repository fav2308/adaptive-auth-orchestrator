"""How a shadow policy's decision differs from the active one (ADR-0029).

Pure: it reads the strings the audit trail stores, so decisions audited before ADR-0029 (no
shadow factor) classify too. The promotion criterion "no divergence toward a more permissive
decision" (ADR-0029) is ``kind == MORE_PERMISSIVE``.

A manual review that the shadow replaces with a HIGH face challenge, because of a rule the
product owner approved (ADR-0031: face instead of review on credit, bureau selfie for a
customer without a face), is its own kind, ``REVIEW_TO_FACE``: it is what that policy is for,
and a failed challenge still ends in manual review. Any other laxer outcome stays
``MORE_PERMISSIVE``.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome
from orchestrator.domain.face_instead_of_review import FACE_INSTEAD_OF_REVIEW
from orchestrator.domain.otp_suspension import BUREAU_SELFIE_WITHOUT_FACE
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
    #: A manual review replaced by a HIGH face challenge under an approved rule (ADR-0031).
    REVIEW_TO_FACE = "review_to_face"


#: Reason codes of the rules that replace a manual review with a face challenge (ADR-0031).
REVIEW_TO_FACE_REASONS = frozenset({FACE_INSTEAD_OF_REVIEW, BUREAU_SELFIE_WITHOUT_FACE})
_FACES = frozenset({FactorType.FACE_BIOMETRICS.value, FactorType.FACE_BUREAU.value})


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
    active: Triple,
    shadow: Triple,
    *,
    compare_factor: bool = True,
    shadow_reasons: tuple[str, ...] = (),
) -> DivergenceKind:
    """Compare both decisions; ``compare_factor=False`` for shadows audited before ADR-0029.

    A shadow without an outcome (``{"error": ...}``) is ``ERROR``. ``shadow_reasons`` are
    the shadow's reason codes, to recognize a review replaced by face (ADR-0031).
    """
    if shadow[0] is None or active[0] is None:
        return DivergenceKind.ERROR
    mine = _spec(shadow[0], shadow[1]).strictness()
    theirs = _spec(active[0], active[1]).strictness()
    if mine > theirs:
        return DivergenceKind.STRICTER
    if mine < theirs:
        if _review_to_face(active, shadow, shadow_reasons):
            return DivergenceKind.REVIEW_TO_FACE
        return DivergenceKind.MORE_PERMISSIVE
    if compare_factor and shadow[2] != active[2]:
        return DivergenceKind.FACTOR
    return DivergenceKind.NONE


def _review_to_face(active: Triple, shadow: Triple, reasons: tuple[str, ...]) -> bool:
    return (
        active[0] == Outcome.MANUAL_REVIEW.value
        and shadow[0] == Outcome.STEP_UP.value
        and _level(shadow[1]) is AssuranceLevel.HIGH
        and shadow[2] in _FACES
        and not REVIEW_TO_FACE_REASONS.isdisjoint(reasons)
    )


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
    reasons = _field(shadow, "reason_codes")
    return divergence_kind(
        active,
        mine,
        compare_factor="selected_factor" in shadow,
        shadow_reasons=tuple(str(c) for c in reasons) if isinstance(reasons, list) else (),
    )
