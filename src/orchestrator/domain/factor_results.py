"""Results returned by authentication factor providers (OTP, biometrics, password).

They carry only outcomes and opaque provider references. Raw biometric data, OTP codes,
passwords and phone numbers never enter the domain (CLAUDE.md rule 9).
"""

from pydantic import BaseModel, Field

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
