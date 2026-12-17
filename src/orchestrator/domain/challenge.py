"""Step-up challenges (FR-6, FR-7): what the user must complete after a ``step_up`` decision.

A challenge is created once and never changes. Everything that happens afterwards is an
append-only :class:`FactorAttempt` (dispatch, verification, factor fallback). The current
state is *derived* from the challenge and its attempts by :func:`derive_state`; it is never
stored as a mutable row (CLAUDE.md rule 5).

Rules (product-owner decisions, Phase 2 plan, items A and B):

* A challenge lives ``DEFAULT_TTL`` (5 min) and allows ``DEFAULT_MAX_ATTEMPTS`` (3) wrong answers.
* OTP factors must be dispatched before they can be verified.
* A failed dispatch makes that factor unavailable; the caller records a ``fallback`` attempt
  switching to the next cheapest factor of the same assurance, or ``exhausted`` when none is left.
* Provider errors during verification do not consume the user's attempts; the TTL bounds retries.
* Failure (attempts exhausted, expired, no factor left) fails safe: ``deny``, or
  ``manual_review`` for credit. Never allow (CLAUDE.md rule 7). A failed bureau selfie (a
  customer without a face, ADR-0031) goes to ``manual_review`` whatever the use case.
* Billing follows "effective result only": OTP when the provider confirms the send, biometrics
  per completed verification, transactional password never.
* Biometrics keep only the result and an opaque provider reference, never raw data (rule 9).
"""

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, ProviderStatus, UseCase
from orchestrator.domain.errors import DomainError
from orchestrator.domain.primitives import FROZEN, Identifier, ReasonCode

DEFAULT_TTL = timedelta(minutes=5)
DEFAULT_MAX_ATTEMPTS = 3
#: Successful OTP sends allowed per challenge (first send + resends). SYNTHETIC, pending PO.
DEFAULT_MAX_DISPATCHES = 3

#: Factors delivered out of band: they must be dispatched before the user can answer.
REQUIRES_DISPATCH: frozenset[FactorType] = frozenset({FactorType.OTP_SMS, FactorType.OTP_WHATSAPP})

#: Factors billed per completed verification (instead of per dispatch).
BILLED_PER_VERIFICATION: frozenset[FactorType] = frozenset(
    {FactorType.FACE_BIOMETRICS, FactorType.FACE_BUREAU}
)

#: Fail-safe outcome when a step-up cannot be completed (CLAUDE.md rule 7).
FAIL_SAFE_OUTCOME: Mapping[UseCase, Outcome] = MappingProxyType(
    {
        UseCase.LOGIN: Outcome.DENY,
        UseCase.PIX: Outcome.DENY,
        UseCase.CREDIT_REQUEST: Outcome.MANUAL_REVIEW,
        UseCase.PROFILE_CHANGE: Outcome.DENY,
    }
)


class AttemptKind(StrEnum):
    DISPATCH = "dispatch"
    VERIFY = "verify"
    FALLBACK = "fallback"


class AttemptResult(StrEnum):
    # dispatch
    SENT = "sent"
    DELIVERY_FAILED = "delivery_failed"
    # verify
    PASSED = "passed"
    REJECTED = "rejected"
    PROVIDER_ERROR = "provider_error"
    # fallback
    SWITCHED = "switched"
    EXHAUSTED = "exhausted"


_RESULTS_BY_KIND: Mapping[AttemptKind, frozenset[AttemptResult]] = MappingProxyType(
    {
        AttemptKind.DISPATCH: frozenset({AttemptResult.SENT, AttemptResult.DELIVERY_FAILED}),
        AttemptKind.VERIFY: frozenset(
            {AttemptResult.PASSED, AttemptResult.REJECTED, AttemptResult.PROVIDER_ERROR}
        ),
        AttemptKind.FALLBACK: frozenset({AttemptResult.SWITCHED, AttemptResult.EXHAUSTED}),
    }
)


class ChallengeStatus(StrEnum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    EXPIRED = "expired"


class Challenge(BaseModel):
    """Immutable record created together with a ``step_up`` decision."""

    model_config = FROZEN

    challenge_id: UUID
    event_id: UUID
    context: ConsumptionContext
    #: Pseudonymous subject; providers resolve the destination (phone, enrollment) from it.
    subject_id: Identifier
    required_assurance: AssuranceLevel
    initial_factor: FactorType
    created_at: AwareDatetime
    expires_at: AwareDatetime
    max_attempts: int = Field(default=DEFAULT_MAX_ATTEMPTS, ge=1, le=10)
    max_dispatches: int = Field(default=DEFAULT_MAX_DISPATCHES, ge=1, le=10)

    @model_validator(mode="after")
    def _consistent(self) -> "Challenge":
        if self.required_assurance is AssuranceLevel.NONE:
            msg = "a challenge requires an assurance level above NONE"
            raise ValueError(msg)
        if self.initial_factor is FactorType.PASSIVE:
            msg = "passive is not a step-up factor"
            raise ValueError(msg)
        if self.expires_at <= self.created_at:
            msg = "expires_at must be after created_at"
            raise ValueError(msg)
        return self

    @property
    def use_case(self) -> UseCase:
        return self.context.use_case


class FactorAttempt(BaseModel):
    """One append-only fact about a challenge. ``seq`` orders them, starting at 1."""

    model_config = FROZEN

    challenge_id: UUID
    seq: int = Field(ge=1)
    kind: AttemptKind
    factor: FactorType
    result: AttemptResult
    occurred_at: AwareDatetime
    #: Opaque provider reference (message id, biometric session id). Never raw personal data.
    provider_reference: Identifier | None = None
    #: The provider call behind a dispatch or a verification, for SLA measurement (ADR-0030);
    #: ``None`` on a fallback and on attempts recorded before it.
    provider: Identifier | None = None
    provider_status: ProviderStatus | None = None
    latency_ms: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _consistent(self) -> "FactorAttempt":
        call = (self.provider, self.provider_status, self.latency_ms)
        if any(v is None for v in call) and any(v is not None for v in call):
            msg = "provider, provider_status and latency_ms go together"
            raise ValueError(msg)
        if self.kind is AttemptKind.FALLBACK and self.provider is not None:
            msg = "a fallback calls no provider"
            raise ValueError(msg)
        if self.result not in _RESULTS_BY_KIND[self.kind]:
            msg = f"result {self.result} is not valid for a {self.kind} attempt"
            raise ValueError(msg)
        if self.kind is AttemptKind.DISPATCH and self.factor not in REQUIRES_DISPATCH:
            msg = f"factor {self.factor} is not dispatched"
            raise ValueError(msg)
        if self.factor is FactorType.PASSIVE:
            msg = "passive is not a step-up factor"
            raise ValueError(msg)
        if self.result is AttemptResult.SENT and self.provider_reference is None:
            msg = "a sent dispatch needs the provider reference to verify the code later"
            raise ValueError(msg)
        return self

    @property
    def billable(self) -> bool:
        """Whether this attempt produced an effective, billable provider result (item A)."""
        if self.kind is AttemptKind.DISPATCH:
            return self.result is AttemptResult.SENT
        if self.kind is AttemptKind.VERIFY and self.factor in BILLED_PER_VERIFICATION:
            return self.result in (AttemptResult.PASSED, AttemptResult.REJECTED)
        return False


class ChallengeState(BaseModel):
    """State derived from a challenge and its attempts at a given instant."""

    model_config = FROZEN

    status: ChallengeStatus
    active_factor: FactorType
    dispatched: bool
    #: Provider reference of the latest successful dispatch of the active factor.
    dispatch_reference: str | None = None
    #: Successful sends across all factors; each one is billed, hence the cap.
    dispatches_sent: int = Field(default=0, ge=0)
    rejected_attempts: int = Field(ge=0)
    remaining_attempts: int = Field(ge=0)
    unavailable_factors: frozenset[FactorType]
    next_seq: int = Field(ge=1)
    reason_codes: tuple[ReasonCode, ...] = ()

    @property
    def is_terminal(self) -> bool:
        return self.status is not ChallengeStatus.PENDING


class ChallengeNotFoundError(DomainError):
    """Unknown challenge, or one owned by another consumer (indistinguishable on purpose)."""

    code = "CHALLENGE_NOT_FOUND"


class ChallengeError(DomainError):
    """An attempt is not acceptable in the challenge's current state."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def derive_state(
    challenge: Challenge, attempts: Iterable[FactorAttempt], now: datetime
) -> ChallengeState:
    """Replay the attempts in ``seq`` order and return the state at ``now``. Pure.

    Raises ``ValueError`` if the attempt log is inconsistent (gaps, wrong challenge, facts
    after a terminal state); that would mean the append-only log was corrupted.
    """
    ordered = sorted(attempts, key=lambda a: a.seq)
    active = challenge.initial_factor
    dispatched = False
    dispatch_reference: str | None = None
    sent = 0
    rejected = 0
    unavailable: set[FactorType] = set()
    status = ChallengeStatus.PENDING
    reasons: list[str] = []

    for expected_seq, attempt in enumerate(ordered, start=1):
        if attempt.challenge_id != challenge.challenge_id:
            msg = f"attempt {attempt.seq} belongs to another challenge"
            raise ValueError(msg)
        if attempt.seq != expected_seq:
            msg = f"attempt log has a gap or duplicate at seq {expected_seq}"
            raise ValueError(msg)
        if status is not ChallengeStatus.PENDING:
            msg = f"attempt {attempt.seq} recorded after the challenge was {status}"
            raise ValueError(msg)
        if attempt.occurred_at >= challenge.expires_at:
            msg = f"attempt {attempt.seq} recorded after the challenge expired"
            raise ValueError(msg)

        if attempt.kind is AttemptKind.FALLBACK:
            if attempt.result is AttemptResult.EXHAUSTED:
                status = ChallengeStatus.FAILED
                reasons.append("CHALLENGE_NO_FACTOR_AVAILABLE")
            else:
                active, dispatched, dispatch_reference = attempt.factor, False, None
            continue

        if attempt.factor is not active:
            msg = f"attempt {attempt.seq} uses {attempt.factor}, active factor is {active}"
            raise ValueError(msg)

        if attempt.kind is AttemptKind.DISPATCH:
            if attempt.result is AttemptResult.SENT:
                dispatched, dispatch_reference = True, attempt.provider_reference
                sent += 1
            else:
                unavailable.add(attempt.factor)
        elif attempt.result is AttemptResult.PASSED:
            status = ChallengeStatus.PASSED
            reasons.append("CHALLENGE_PASSED")
        elif attempt.result is AttemptResult.REJECTED:
            rejected += 1
            if rejected >= challenge.max_attempts:
                status = ChallengeStatus.FAILED
                reasons.append("CHALLENGE_MAX_ATTEMPTS")

    if status is ChallengeStatus.PENDING and now >= challenge.expires_at:
        status = ChallengeStatus.EXPIRED
        reasons.append("CHALLENGE_EXPIRED")

    return ChallengeState(
        status=status,
        active_factor=active,
        dispatched=dispatched,
        dispatch_reference=dispatch_reference,
        dispatches_sent=sent,
        rejected_attempts=rejected,
        remaining_attempts=max(challenge.max_attempts - rejected, 0),
        unavailable_factors=frozenset(unavailable),
        next_seq=len(ordered) + 1,
        reason_codes=tuple(reasons),
    )


def ensure_can_verify(state: ChallengeState, factor: FactorType) -> None:
    """Guard for a user answer. Raises :class:`ChallengeError` with a stable code."""
    if state.is_terminal:
        raise ChallengeError("CHALLENGE_CLOSED", f"challenge is already {state.status}")
    if state.active_factor in state.unavailable_factors:
        raise ChallengeError(
            "CHALLENGE_FACTOR_UNAVAILABLE", "active factor failed; a fallback is required"
        )
    if factor is not state.active_factor:
        raise ChallengeError(
            "CHALLENGE_WRONG_FACTOR", f"expected {state.active_factor}, got {factor}"
        )
    if factor in REQUIRES_DISPATCH and not state.dispatched:
        raise ChallengeError("CHALLENGE_NOT_DISPATCHED", f"{factor} was not delivered yet")


def ensure_can_dispatch(challenge: Challenge, state: ChallengeState) -> None:
    """Guard for (re)sending the active factor."""
    if state.is_terminal:
        raise ChallengeError("CHALLENGE_CLOSED", f"challenge is already {state.status}")
    if state.active_factor not in REQUIRES_DISPATCH:
        raise ChallengeError(
            "CHALLENGE_NOT_DISPATCHABLE", f"{state.active_factor} is not dispatched"
        )
    if state.active_factor in state.unavailable_factors:
        raise ChallengeError(
            "CHALLENGE_FACTOR_UNAVAILABLE", "active factor failed; a fallback is required"
        )
    if state.dispatches_sent >= challenge.max_dispatches:
        raise ChallengeError(
            "CHALLENGE_DISPATCH_LIMIT", f"at most {challenge.max_dispatches} sends per challenge"
        )


def final_outcome(challenge: Challenge, state: ChallengeState) -> Outcome | None:
    """Decision outcome once the challenge is over; ``None`` while it is pending."""
    if state.status is ChallengeStatus.PENDING:
        return None
    if state.status is ChallengeStatus.PASSED:
        return Outcome.ALLOW
    if challenge.initial_factor is FactorType.FACE_BUREAU:
        # Decision C (ADR-0031): the selfie replaced a manual review; failing it goes back there.
        return Outcome.MANUAL_REVIEW
    return FAIL_SAFE_OUTCOME[challenge.use_case]
