"""Closed vocabularies of the domain."""

from enum import IntEnum, StrEnum


class UseCase(StrEnum):
    """Journey that triggered the authentication event (PRD §5)."""

    LOGIN = "login"
    PIX = "pix"
    CREDIT_REQUEST = "credit_request"
    PROFILE_CHANGE = "profile_change"


class Channel(StrEnum):
    APP = "app"
    WEB = "web"


class FactorType(StrEnum):
    """Authentication factors the orchestrator can select (PRD §5)."""

    PASSIVE = "passive"
    TRANSACTIONAL_PASSWORD = "transactional_password"  # noqa: S105 - factor name, not a secret
    OTP_SMS = "otp_sms"
    OTP_WHATSAPP = "otp_whatsapp"
    FACE_BIOMETRICS = "face_biometrics"
    #: Selfie against the face bureau (ADR-0031): only for a customer without a face, never
    #: chosen by cost (it is not in the factor catalog). The value is its billable item.
    FACE_BUREAU = "face_bureau_match"


class Outcome(StrEnum):
    """Policy engine outcomes (FR-4)."""

    ALLOW = "allow"
    STEP_UP = "step_up"
    DENY = "deny"
    MANUAL_REVIEW = "manual_review"


class AssuranceLevel(IntEnum):
    """Ordered assurance levels; a factor satisfies a requirement if its level is >=."""

    NONE = 0
    LOW = 1
    SUBSTANTIAL = 2
    HIGH = 3


class CostCategory(StrEnum):
    FACTOR = "factor"
    ENRICHMENT = "enrichment"
    #: Out-of-band LLM calls (agents, explanations), ADR-0018.
    LLM = "llm"


class ProviderStatus(StrEnum):
    """Outcome of a call to an external provider."""

    OK = "ok"
    TIMEOUT = "timeout"
    ERROR = "error"
