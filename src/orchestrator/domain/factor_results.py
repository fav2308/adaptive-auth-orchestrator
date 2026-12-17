"""Results returned by authentication factor providers (OTP, biometrics, password).

They carry only outcomes and opaque provider references. Raw biometric data, OTP codes,
passwords and phone numbers never enter the domain (CLAUDE.md rule 9).
"""

from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from orchestrator.domain.enums import FactorType
from orchestrator.domain.primitives import FROZEN, Identifier, UnitInterval


class OtpDispatch(BaseModel):
    """The provider accepted an OTP for delivery on ``channel``."""

    model_config = FROZEN

    channel: FactorType
    #: Provider message id; used later to verify the code. Not personal data.
    provider_reference: Identifier


class BiometricVerification(BaseModel):
    """Outcome of a face match + liveness check. Never the image or template itself."""

    model_config = FROZEN

    passed: bool
    #: Provider session id, kept for audit and disputes instead of the raw capture.
    provider_reference: Identifier
    liveness_score: UnitInterval


class FaceBureauMatch(BaseModel):
    """A selfie checked against the face bureau (ADR-0031). Never an image or a template.

    ``matched``: 1:1 against the photo of the subject's identity document. ``other_identities``:
    1:N, how many other identities (CPFs) the bureau holds with the same face; a count only,
    never who they are.
    """

    model_config = FROZEN

    matched: bool
    other_identities: int = Field(ge=0)
    #: Bureau consultation id, kept for audit and disputes instead of the capture.
    provider_reference: Identifier


class FaceEnrollment(BaseModel):
    """Whether the subject has a face enrolled for 1:1 match, and its provenance (ADR-0031).

    ``bureau_checked_at``: when onboarding checked the enrolled face against the face bureau
    (1:1 with the document photo, 1:N search); ``None`` when it never was. Only a checked
    enrollment resists credit abuse (matrix v2).
    """

    model_config = FROZEN

    enrolled: bool
    bureau_checked_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _checked_means_enrolled(self) -> "FaceEnrollment":
        if self.bureau_checked_at is not None and not self.enrolled:
            msg = "only an enrolled face can be bureau-checked"
            raise ValueError(msg)
        return self

    @property
    def bureau_checked(self) -> bool:
        return self.bureau_checked_at is not None


def bureau_checked_iso(enrollment: FaceEnrollment | None) -> str | None:
    at: datetime | None = enrollment.bureau_checked_at if enrollment else None
    return at.isoformat() if at else None
