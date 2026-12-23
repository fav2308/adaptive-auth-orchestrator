"""Bank entities. SYNTHETIC data only; no raw biometrics, no app signals (ADR-0052 §1, §2)."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from bank_sim.domain.why import WhyCategory

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class Identity(BaseModel):
    """A SYNTHETIC person the bank offers in onboarding (the identity is never typed in)."""

    model_config = _FROZEN

    identity_id: str
    #: The customer number the account gets when opened (``bank-cust-<n>``).
    customer_no: int
    name: str
    cpf: str
    phone: str
    email: str
    city: str


class Customer(BaseModel):
    model_config = _FROZEN

    customer_no: int
    handle: str
    name: str
    cpf: str
    phone: str
    email: str
    account_number: str
    #: argon2id; ``None`` until set after onboarding.
    password_hash: str | None
    credit_limit_brl: Decimal
    identity_id: str | None
    created_at: datetime
    failed_logins: int = 0
    locked_until: datetime | None = None

    @property
    def first_name(self) -> str:
        return self.name.split(" ", 1)[0]


class Binding(BaseModel):
    """An install bound to a customer (at most 2 active, ADR-0052 q3)."""

    model_config = _FROZEN

    binding_id: UUID
    customer_no: int
    install_id: UUID
    #: HMAC-SHA256 under ``BANK_DEVICE_KEY`` of the digest the app sends at login, so the
    #: stored value is not itself a credential (QA 5.3 M1); the secret is never stored.
    credential_hmac: str
    bound_at: datetime
    last_seen_at: datetime
    unbound_at: datetime | None = None


class Session(BaseModel):
    model_config = _FROZEN

    token_sha256: str
    customer_no: int
    binding_id: UUID
    created_at: datetime
    last_seen_at: datetime
    revoked_at: datetime | None = None


class PendingKind(StrEnum):
    ONBOARDING = "onboarding"
    BIND = "bind"
    LOGIN = "login"
    PIX = "pix"
    CREDIT = "credit"


class PendingStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    IN_REVIEW = "in_review"


class Pending(BaseModel):
    """An action waiting for its challenge; finished by the challenge relay."""

    model_config = _FROZEN

    pending_id: UUID
    kind: PendingKind
    event_id: UUID
    challenge_id: UUID
    why_category: WhyCategory
    created_at: datetime
    expires_at: datetime
    status: PendingStatus = PendingStatus.PENDING
    customer_no: int | None = None
    identity_id: str | None = None
    operation_id: UUID | None = None
    binding_id: UUID | None = None
    #: The flow token of an action without a session (onboarding, binding), as SHA-256.
    flow_token_sha256: str | None = None
    install_id: UUID | None = None
    #: The install's credential verifier until the binding is made; cleared when it ends.
    credential_hmac: str | None = None
    replace_binding_id: UUID | None = None
    #: Was it a demo scenario event (marker only, for the demo log).
    scenario: str | None = None


class OperationKind(StrEnum):
    PIX = "pix"
    CREDIT = "credit"


class OperationStatus(StrEnum):
    AWAITING_CHALLENGE = "awaiting_challenge"
    COMPLETED = "completed"
    DENIED = "denied"
    IN_REVIEW = "in_review"


class Operation(BaseModel):
    """A Pix sent or a loan requested, and where it stands."""

    model_config = _FROZEN

    operation_id: UUID
    customer_no: int
    kind: OperationKind
    event_id: UUID
    amount_brl: Decimal
    details: dict[str, Any]
    status: OperationStatus
    created_at: datetime
    updated_at: datetime
    why_category: WhyCategory | None = None
    review_deadline: datetime | None = None
    #: ``released``, ``denied`` or ``expired`` once a review ended; ``not_reviewed`` when
    #: the orchestrator has no review case for it; ``insufficient_funds`` or
    #: ``limit_exceeded`` when the balance or today's Pix limit no longer covered it.
    result: str | None = None
    #: Why it is in review: ``decision`` (the orchestrator held it) or ``challenge`` (its
    #: challenge failed and the fail-safe sends credit to review).
    review_origin: str | None = None


class LedgerKind(StrEnum):
    OPENING_CREDIT = "opening_credit"
    PIX_OUT = "pix_out"
    PIX_HOLD = "pix_hold"
    PIX_HOLD_RELEASE = "pix_hold_release"
    CREDIT_DISBURSEMENT = "credit_disbursement"


class LedgerEntry(BaseModel):
    """Append-only: the balance is the sum of a customer's entries."""

    model_config = _FROZEN

    entry_id: UUID
    customer_no: int
    kind: LedgerKind
    amount_brl: Decimal
    created_at: datetime
    operation_id: UUID | None = None


class LoginResult(StrEnum):
    OK = "ok"
    CONFIRMED = "confirmed"
    BLOCKED = "blocked"


class LoginRecord(BaseModel):
    """Append-only, customer-safe: no reason code, no score, a state at most (design SEC-15)."""

    model_config = _FROZEN

    record_id: UUID
    customer_no: int
    occurred_at: datetime
    result: LoginResult
    binding_id: UUID | None = None
    factor: str | None = None
    region: str | None = None


class EventLogEntry(BaseModel):
    """The demo panel's event log (design DEMO-01), written only in demo mode."""

    model_config = _FROZEN

    event_id: UUID
    occurred_at: datetime
    use_case: str
    outcome: str
    customer_no: int | None = None
    amount_brl: Decimal | None = None
    why_category: WhyCategory | None = None
    review_deadline: datetime | None = None
    scenario: str | None = None


class IdempotencyState(StrEnum):
    IN_PROGRESS = "in_progress"
    DONE = "done"
    ABORTED = "aborted"


class IdempotencyRecord(BaseModel):
    model_config = _FROZEN

    scope: str
    key: str
    fingerprint: str
    state: IdempotencyState
    #: The event time of the first try, reused by a retry (the orchestrator's fingerprint
    #: covers the timestamp).
    started_at: datetime
    #: When the current owner took the record (first try or takeover); staleness runs from
    #: here. ``None``: the first try (``started_at``).
    claimed_at: datetime | None = None
    status_code: int | None = None
    body: dict[str, Any] | None = None
