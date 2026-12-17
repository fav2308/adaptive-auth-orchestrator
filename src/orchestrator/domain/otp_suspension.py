"""Face on profile change and OTP suspension (rule fine-tuning, block 2, step 3; ADR-0027).

Product-owner strategy:

- every profile change is confirmed with face 1:1 (policy-v4 bands);
- a customer without an enrolled face cannot do that, so the change goes to manual review;
- a definitive face failure on a profile change (attempts exhausted) denies the change and
  suspends OTP for the customer: no OTP is chosen for them in any use case, and decisions say
  ``OTP_SUSPENDED_FACE_REQUIRED`` so the app can ask them to validate their face;
- a passed face challenge (any use case) restores OTP, and so does an analyst after a manual
  analysis; a suspension never expires on its own, and no other use case suspends.

Suspensions and restorations are append-only events; the latest one is the customer's state.
Pure: the reads and writes live in the application and the adapters.
"""

from collections.abc import Iterable
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from orchestrator.domain.factor_results import FaceBureauMatch
from orchestrator.domain.primitives import FROZEN, Identifier

#: Reason code of a decision that could not use OTP because it is suspended.
OTP_SUSPENDED = "OTP_SUSPENDED_FACE_REQUIRED"
#: Reason code of a decision sent to manual review because there is no face to compare.
FACE_NOT_ENROLLED = "FACE_NOT_ENROLLED"
#: Reason code of a decision that asks a customer without a face for a bureau selfie.
BUREAU_SELFIE_WITHOUT_FACE = "BUREAU_SELFIE_WITHOUT_FACE"
#: Reason code of a challenge whose passed bureau selfie enrolled the face.
FACE_ENROLLED_BY_BUREAU = "FACE_ENROLLED_BY_BUREAU"
#: Reason code of a challenge whose bureau selfie passed but the enrollment failed.
FACE_ENROLLMENT_FAILED = "FACE_ENROLLMENT_FAILED"
#: Reason code of a challenge whose face failure suspended OTP.
OTP_SUSPENDED_BY_FACE_FAILURE = "OTP_SUSPENDED_BY_FACE_FAILURE"
#: Reason code of a challenge whose passed face restored OTP.
OTP_RESTORED_BY_FACE = "OTP_RESTORED_BY_FACE"


def _canonical_use_cases(value: tuple[UseCase, ...]) -> tuple[UseCase, ...]:
    """Sorted and unique, so the policy's content hash does not depend on the file's order."""
    return tuple(sorted(set(value)))


class OtpSuspensionRule(BaseModel):
    """Part of a policy: a definitive face failure on these use cases suspends OTP."""

    model_config = FROZEN

    on_face_failure: tuple[UseCase, ...]

    @field_validator("on_face_failure")
    @classmethod
    def _canonical(cls, value: tuple[UseCase, ...]) -> tuple[UseCase, ...]:
        return _canonical_use_cases(value)


class FaceEnrollmentRule(BaseModel):
    """Part of a policy: without an enrolled face, these use cases go to manual review."""

    model_config = FROZEN

    manual_review_without_face: tuple[UseCase, ...]

    @field_validator("manual_review_without_face")
    @classmethod
    def _canonical(cls, value: tuple[UseCase, ...]) -> tuple[UseCase, ...]:
        return _canonical_use_cases(value)


class BureauSelfieRule(BaseModel):
    """Part of a policy: on these use cases, a customer without an enrolled face takes a bureau
    selfie instead of manual review (ADR-0031, decision C). A subset of the use cases that the
    face enrollment rule checks, since only that rule looks the enrollment up."""

    model_config = FROZEN

    use_cases: tuple[UseCase, ...] = Field(min_length=1)

    @field_validator("use_cases")
    @classmethod
    def _canonical(cls, value: tuple[UseCase, ...]) -> tuple[UseCase, ...]:
        return _canonical_use_cases(value)


class FaceInsteadOfReviewRule(BaseModel):
    """Part of a policy: on these use cases, a score-band manual review becomes a face 1:1
    challenge when the customer's face was checked against the bureau (ADR-0031)."""

    model_config = FROZEN

    use_cases: tuple[UseCase, ...] = Field(min_length=1)

    @field_validator("use_cases")
    @classmethod
    def _canonical(cls, value: tuple[UseCase, ...]) -> tuple[UseCase, ...]:
        return _canonical_use_cases(value)


class SuspensionKind(StrEnum):
    SUSPENDED = "suspended"
    RESTORED = "restored"


class OtpSuspensionEvent(BaseModel):
    """One append-only change of a subject's OTP state.

    Caused either by a face challenge (``challenge_id``) or, for a restoration only, by an
    analyst after a manual analysis (``reviewer``); exactly one of the two is set.
    ``event_id`` is the challenge's event, or the audit entry's own id for a manual one.
    """

    model_config = FROZEN

    suspension_event_id: UUID
    subject_id: Identifier
    kind: SuspensionKind
    challenge_id: UUID | None = None
    reviewer: Identifier | None = None
    event_id: UUID
    occurred_at: AwareDatetime

    @model_validator(mode="after")
    def _one_cause(self) -> "OtpSuspensionEvent":
        if (self.challenge_id is None) == (self.reviewer is None):
            msg = "a suspension event has either a challenge_id or a reviewer"
            raise ValueError(msg)
        if self.reviewer is not None and self.kind is not SuspensionKind.RESTORED:
            msg = "an analyst can only restore OTP, never suspend it"
            raise ValueError(msg)
        return self


def is_suspended(events: Iterable[OtpSuspensionEvent]) -> bool:
    """Whether the latest event (by time) suspends OTP; no events: not suspended."""
    latest = max(events, key=lambda e: e.occurred_at, default=None)
    return latest is not None and latest.kind is SuspensionKind.SUSPENDED


def suspension_change(
    *,
    use_case: UseCase,
    face_failed: bool,
    face_passed: bool,
    suspended: bool,
    rule: OtpSuspensionRule | None,
) -> SuspensionKind | None:
    """What a face challenge that just ended does to the subject's OTP state.

    A failure suspends only on a use case the active policy names (and only if not already
    suspended); a pass restores only a suspended subject. Anything else changes nothing.
    """
    if face_failed and not suspended and rule is not None and use_case in rule.on_face_failure:
        return SuspensionKind.SUSPENDED
    if face_passed and suspended:
        return SuspensionKind.RESTORED
    return None


def manual_review_without_face(decision: Decision) -> Decision:
    """The decision when the face challenge cannot happen: no enrolled face to compare."""
    return Decision(
        event_id=decision.event_id,
        outcome=Outcome.MANUAL_REVIEW,
        required_assurance=AssuranceLevel.NONE,
        selected_factor=None,
        policy_version=decision.policy_version,
        reason_codes=(*decision.reason_codes, FACE_NOT_ENROLLED),
    )


def bureau_selfie_without_face(decision: Decision) -> Decision:
    """The decision for a customer without a face who can take a bureau selfie (ADR-0031)."""
    return Decision(
        event_id=decision.event_id,
        outcome=Outcome.STEP_UP,
        required_assurance=AssuranceLevel.HIGH,
        selected_factor=FactorType.FACE_BUREAU,
        policy_version=decision.policy_version,
        reason_codes=(*decision.reason_codes, BUREAU_SELFIE_WITHOUT_FACE),
    )


def bureau_selfie_passes(match: FaceBureauMatch) -> bool:
    """The selfie matches the document photo, and the bureau holds the face under no other
    identity: a face found under other identities (a face farm) fails, fail safe."""
    return match.matched and match.other_identities == 0
