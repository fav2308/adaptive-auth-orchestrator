"""Challenge use cases: send the factor, verify the user's answer, read the state (FR-6, FR-7).

Runs after a ``step_up`` decision, outside the decision's 300 ms budget. Every step is
recorded atomically through the journal: the new attempts, the factor cost events (only for
effective results) and one audit entry linked to the decision's event.

Answers (OTP code, password, biometric capture reference) are never stored, logged or
included in the idempotency fingerprint.

A face challenge that ends changes the subject's OTP state (ADR-0027): a definitive failure on a
use case the active policy names suspends OTP, a pass restores it; the suspension event is
written in the same unit as the attempt. While suspended, an OTP is never sent: dispatch falls
back to the next eligible factor.

A bureau selfie (a customer without a face, ADR-0031) is checked against the face bureau: it
passes when the selfie matches the document photo and the face is under no other identity. A
pass enrolls the capture as the customer's face, checked against the bureau, before the attempt
is recorded (the provider's enrollment is idempotent per subject); an enrollment failure does
not undo the pass, it is recorded with ``FACE_ENROLLMENT_FAILED`` and the next profile change
asks for the selfie again.

Only one dispatch or verification runs per challenge at a time (``locks``, shared across
processes when Redis is configured). Without it, two concurrent requests would both call the
provider, which bills both, while only one attempt and cost event could be recorded.

A challenge that passes releases the typing sample its decision held for the customer's cadence
baseline (ADR-0052 §4, open question 6), after the attempt is recorded. A failure there is
logged and never fails the verification.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, TypeVar
from uuid import UUID

from pydantic import JsonValue

from orchestrator.application.budgets import budgets_for
from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.application.idempotency import IdempotentResult, run_idempotent
from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.challenge import (
    REQUIRES_DISPATCH,
    AttemptKind,
    AttemptResult,
    Challenge,
    ChallengeError,
    ChallengeNotFoundError,
    ChallengeState,
    ChallengeStatus,
    FactorAttempt,
    derive_state,
    ensure_can_dispatch,
    ensure_can_verify,
    final_outcome,
)
from orchestrator.domain.consumer import ConsumerRejection
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory, FactorType, ProviderStatus
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.factors import (
    FACE_BUREAU_SPEC,
    FACTOR_CATALOG_V1,
    FactorSpec,
    NoEligibleFactorError,
    select_factor,
)
from orchestrator.domain.idempotency import IdempotencyConflictError
from orchestrator.domain.otp_suspension import (
    FACE_ENROLLED_BY_BUREAU,
    FACE_ENROLLMENT_FAILED,
    OTP_RESTORED_BY_FACE,
    OTP_SUSPENDED_BY_FACE_FAILURE,
    OtpSuspensionEvent,
    SuspensionKind,
    bureau_selfie_passes,
    is_suspended,
    suspension_change,
)
from orchestrator.domain.sim_check import OTP_FACTORS
from orchestrator.ports.behavior_baseline import BehaviorBaselineStore
from orchestrator.ports.challenge_store import ChallengeStore, OtpSuspensionStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.factors import (
    BiometricsProvider,
    FaceBureauProvider,
    FaceEnroller,
    OtpProvider,
    TransactionalPasswordVerifier,
)
from orchestrator.ports.idempotency import IdempotencyStore
from orchestrator.ports.policy_registry import PolicyRegistry
from orchestrator.ports.price_catalog import PriceCatalog
from orchestrator.ports.providers import ProviderError

T = TypeVar("T")
logger = logging.getLogger(__name__)
_ZERO = Decimal("0.0000")
#: Lock scope in the lock store; ``:`` cannot appear in a consumer_id (Identifier).
_LOCK_SCOPE = "challenge:lock"
#: A held lock expires after this, so a crashed worker cannot block a challenge for long.
LOCK_TTL = timedelta(seconds=30)


@dataclass(frozen=True)
class _Timed[R]:
    """A factor provider call: its value (``None`` when it failed) and how it went."""

    value: R | None
    provider: str
    status: ProviderStatus
    latency_ms: int


@dataclass
class ChallengeService:
    challenges: ChallengeStore
    otp: OtpProvider
    biometrics: BiometricsProvider
    password: TransactionalPasswordVerifier
    prices: PriceCatalog
    consumers: ConsumerRegistry
    journal: DecisionJournal
    idempotency: IdempotencyStore
    #: Per-challenge mutex: an idempotency store (TTL ``LOCK_TTL``) used only for
    #: reserve/release, never complete.
    locks: IdempotencyStore
    factor_catalog: tuple[FactorSpec, ...] = field(default=FACTOR_CATALOG_V1)
    timeout_ms: int = 2000
    clock: Clock = utc_now
    id_factory: IdFactory = new_id
    #: OTP suspension (ADR-0027): the log, and the policies whose active one says which use
    #: cases suspend. Without ``suspensions`` OTP is never suspended nor checked.
    suspensions: OtpSuspensionStore | None = None
    policies: PolicyRegistry | None = None
    #: Bureau selfie (ADR-0031): the bureau, its factor spec and timeout, and the enrollment
    #: at the biometrics provider. Without ``face_bureau`` the selfie cannot be verified
    #: (provider error), and the decision service must not offer it.
    face_bureau: FaceBureauProvider | None = None
    face_enroller: FaceEnroller | None = None
    bureau_spec: FactorSpec = field(default=FACE_BUREAU_SPEC)
    face_bureau_timeout_ms: int = 2000
    #: Typing cadence baseline (ADR-0052 §4): a passed challenge releases its held sample.
    baseline: BehaviorBaselineStore | None = None
    baseline_timeout_ms: int = 20

    # --- use cases ------------------------------------------------------------------------

    async def view(self, consumer_id: str, challenge_id: UUID) -> dict[str, JsonValue]:
        challenge = await self._load(consumer_id, challenge_id)
        state = derive_state(challenge, await self.challenges.attempts(challenge_id), self.clock())
        return _view(challenge, state, last=None, attempt_cost=_ZERO)

    async def dispatch(
        self, consumer_id: str, challenge_id: UUID, idempotency_key: str
    ) -> IdempotentResult:
        """Send (or resend) the active OTP; on delivery failure fall back to another factor."""
        challenge = await self._load(consumer_id, challenge_id)
        return await run_idempotent(
            self.idempotency,
            scope=consumer_id,
            key=idempotency_key,
            request={"op": "dispatch", "challenge_id": str(challenge_id)},
            operation=lambda: self._locked(challenge, lambda: self._dispatch(challenge)),
        )

    async def verify(
        self,
        consumer_id: str,
        challenge_id: UUID,
        factor: FactorType,
        answer: str,
        idempotency_key: str,
    ) -> IdempotentResult:
        """Check the user's answer for the active factor."""
        challenge = await self._load(consumer_id, challenge_id)
        return await run_idempotent(
            self.idempotency,
            scope=consumer_id,
            key=idempotency_key,
            # The answer is deliberately left out: it must not be persisted, even hashed.
            request={"op": "verify", "challenge_id": str(challenge_id), "factor": factor.value},
            operation=lambda: self._locked(
                challenge, lambda: self._verify(challenge, factor, answer)
            ),
        )

    # --- steps ----------------------------------------------------------------------------

    async def _dispatch(self, challenge: Challenge) -> dict[str, JsonValue]:
        now = self.clock()
        state = await self._state(challenge, now)
        ensure_can_dispatch(challenge, state)

        new: list[FactorAttempt] = []
        unavailable = set(state.unavailable_factors)
        factor: FactorType | None = state.active_factor
        seq = state.next_seq
        extra: dict[str, JsonValue] = {}
        if state.active_factor in OTP_FACTORS and await self._otp_suspended(challenge.subject_id):
            # Suspended after the decision (ADR-0027): never send a code, fall back instead.
            extra["otp_suspended"] = True
            unavailable |= OTP_FACTORS
            factor = self._fall_back(challenge, state.active_factor, unavailable, seq, now, new)
            seq += 1
        while factor is not None and factor in REQUIRES_DISPATCH:
            attempt = await self._send(challenge, factor, seq, now)
            new.append(attempt)
            seq += 1
            if attempt.result is AttemptResult.SENT:
                break
            unavailable.add(factor)
            factor = self._fall_back(challenge, factor, unavailable, seq, now, new)
            seq += 1
        return await self._record(
            challenge, state, new, now, audit_type="challenge_dispatch", extra=extra
        )

    def _fall_back(
        self,
        challenge: Challenge,
        factor: FactorType,
        unavailable: set[FactorType],
        seq: int,
        now: datetime,
        new: list[FactorAttempt],
    ) -> FactorType | None:
        """Append a fallback attempt; the next factor, or ``None`` when none is left."""
        try:
            choice = select_factor(
                challenge.required_assurance,
                self.factor_catalog,
                self._unit_costs(now),
                frozenset(unavailable),
            )
        except NoEligibleFactorError:
            new.append(
                self._attempt(
                    challenge, seq, AttemptKind.FALLBACK, factor, AttemptResult.EXHAUSTED, now
                )
            )
            return None
        new.append(
            self._attempt(
                challenge,
                seq,
                AttemptKind.FALLBACK,
                choice.spec.factor,
                AttemptResult.SWITCHED,
                now,
            )
        )
        return choice.spec.factor

    async def _verify(
        self, challenge: Challenge, factor: FactorType, answer: str
    ) -> dict[str, JsonValue]:
        now = self.clock()
        state = await self._state(challenge, now)
        ensure_can_verify(state, factor)

        reference: str | None = None
        extra: dict[str, JsonValue] = {}
        call: _Timed[Any]
        if factor in REQUIRES_DISPATCH:
            if state.dispatch_reference is None:  # pragma: no cover - ensure_can_verify
                raise ChallengeError("CHALLENGE_NOT_DISPATCHED", "no delivered code")
            reference = state.dispatch_reference
            call = await self._call(self.otp.name, self.otp.verify(reference, answer))
            passed = call.value
        elif factor is FactorType.FACE_BUREAU:
            call, passed, reference = await self._bureau_selfie(challenge, answer, now, extra)
        elif factor is FactorType.FACE_BIOMETRICS:
            call = await self._call(
                self.biometrics.name, self.biometrics.verify(challenge.subject_id, answer)
            )
            if call.value is not None:
                bio = call.value
                passed, reference = bio.passed, bio.provider_reference
                extra["liveness_score"] = bio.liveness_score
        else:
            call = await self._call(
                self.password.name, self.password.verify(challenge.subject_id, answer)
            )
            passed = call.value
        if call.status is ProviderStatus.OK:
            result = AttemptResult.PASSED if passed else AttemptResult.REJECTED
        else:
            result = AttemptResult.PROVIDER_ERROR

        attempt = self._attempt(
            challenge, state.next_seq, AttemptKind.VERIFY, factor, result, now, reference, call
        )
        return await self._record(
            challenge, state, [attempt], now, audit_type="challenge_verify", extra=extra
        )

    async def _bureau_selfie(
        self, challenge: Challenge, capture: str, now: datetime, extra: dict[str, JsonValue]
    ) -> tuple["_Timed[Any]", bool, str | None]:
        """Check the selfie with the bureau and, on a pass, enroll it (ADR-0031)."""
        if self.face_bureau is None:
            return _Timed(None, self.bureau_spec.provider, ProviderStatus.ERROR, 0), False, None
        call = await self._call(
            self.face_bureau.name,
            self.face_bureau.match(challenge.subject_id, capture),
            self.face_bureau_timeout_ms,
        )
        match = call.value
        if match is None:
            return call, False, None
        extra["other_identities"] = match.other_identities
        passed = bureau_selfie_passes(match)
        if passed:
            enrolled = None
            if self.face_enroller is not None:
                enroll = await self._call(
                    self.face_enroller.name,
                    self.face_enroller.enroll(challenge.subject_id, capture, bureau_checked_at=now),
                )
                enrolled = enroll.value
            extra["face_enrollment"] = (
                FACE_ENROLLED_BY_BUREAU if enrolled is not None else FACE_ENROLLMENT_FAILED
            )
        return call, passed, match.provider_reference

    # --- helpers --------------------------------------------------------------------------

    async def _load(self, consumer_id: str, challenge_id: UUID) -> Challenge:
        """The caller's challenge; the caller must still be a registered, active consumer."""
        consumer = await self.consumers.get(consumer_id)
        if consumer is None:
            raise ConsumerRejectedError(
                ConsumerRejection.UNKNOWN_CONSUMER, "consumer is not registered"
            )
        if not consumer.active:
            raise ConsumerRejectedError(ConsumerRejection.CONSUMER_INACTIVE, "consumer is inactive")
        challenge = await self.challenges.get(challenge_id)
        if challenge is None or challenge.context.consumer_id != consumer_id:
            msg = f"challenge {challenge_id} not found"
            raise ChallengeNotFoundError(msg)
        return challenge

    async def _locked(
        self, challenge: Challenge, step: Callable[[], Awaitable[dict[str, JsonValue]]]
    ) -> dict[str, JsonValue]:
        """Run ``step`` holding the challenge's lock; a concurrent request gets 409 BUSY."""
        key = str(challenge.challenge_id)
        try:
            await self.locks.reserve(_LOCK_SCOPE, key, "lock")
        except IdempotencyConflictError as exc:
            msg = "another request is in progress for this challenge; retry shortly"
            raise ChallengeError("CHALLENGE_BUSY", msg) from exc
        try:
            return await step()
        finally:
            await self.locks.release(_LOCK_SCOPE, key)

    async def _state(self, challenge: Challenge, now: datetime) -> ChallengeState:
        attempts = await self.challenges.attempts(challenge.challenge_id)
        return derive_state(challenge, attempts, now)

    async def _call(
        self, provider: str, call: Awaitable[T], timeout_ms: int | None = None
    ) -> "_Timed[T]":
        """Call a factor provider under its timeout; never raises for its failure."""
        start = time.perf_counter()
        value: T | None = None
        try:
            value = await asyncio.wait_for(call, timeout=(timeout_ms or self.timeout_ms) / 1000)
            status = ProviderStatus.OK
        except TimeoutError:
            status = ProviderStatus.TIMEOUT
        except ProviderError:
            status = ProviderStatus.ERROR
        latency_ms = int((time.perf_counter() - start) * 1000)
        return _Timed(value, provider, status, latency_ms)

    async def _send(
        self, challenge: Challenge, factor: FactorType, seq: int, now: datetime
    ) -> FactorAttempt:
        call = await self._call(
            self.otp.name, self.otp.send(factor, challenge.challenge_id, challenge.subject_id, seq)
        )
        if call.value is None:
            return self._attempt(
                challenge,
                seq,
                AttemptKind.DISPATCH,
                factor,
                AttemptResult.DELIVERY_FAILED,
                now,
                call=call,
            )
        return self._attempt(
            challenge,
            seq,
            AttemptKind.DISPATCH,
            factor,
            AttemptResult.SENT,
            now,
            call.value.provider_reference,
            call,
        )

    @staticmethod
    def _attempt(
        challenge: Challenge,
        seq: int,
        kind: AttemptKind,
        factor: FactorType,
        result: AttemptResult,
        now: datetime,
        reference: str | None = None,
        call: "_Timed[Any] | None" = None,
    ) -> FactorAttempt:
        return FactorAttempt(
            challenge_id=challenge.challenge_id,
            seq=seq,
            kind=kind,
            factor=factor,
            result=result,
            occurred_at=now,
            provider_reference=reference,
            provider=call.provider if call else None,
            provider_status=call.status if call else None,
            latency_ms=call.latency_ms if call else None,
        )

    def _spec(self, factor: FactorType) -> FactorSpec:
        return next(s for s in (*self.factor_catalog, self.bureau_spec) if s.factor is factor)

    def _unit_costs(self, at: datetime) -> dict[FactorType, Decimal]:
        return {
            spec.factor: self.prices.price_for(spec.factor, spec.provider, at).unit_cost_brl
            for spec in self.factor_catalog
        }

    def _cost_events(
        self, challenge: Challenge, attempts: Sequence[FactorAttempt], now: datetime
    ) -> list[CostEvent]:
        events: list[CostEvent] = []
        for attempt in attempts:
            if not attempt.billable:
                continue
            spec = self._spec(attempt.factor)
            price = self.prices.price_for(attempt.factor, spec.provider, now)
            events.append(
                CostEvent(
                    cost_event_id=self.id_factory(),
                    context=challenge.context,
                    category=CostCategory.FACTOR,
                    item=attempt.factor.value,
                    provider=spec.provider,
                    unit_cost_brl=price.unit_cost_brl,
                    cost_brl=price.unit_cost_brl,
                    price_version=price.price_version,
                    triggered_by_event_id=challenge.event_id,
                    timestamp=now,
                )
            )
        return events

    async def _record(
        self,
        challenge: Challenge,
        before: ChallengeState,
        new: list[FactorAttempt],
        now: datetime,
        *,
        audit_type: str,
        extra: dict[str, JsonValue] | None = None,
    ) -> dict[str, JsonValue]:
        attempts = [*await self.challenges.attempts(challenge.challenge_id), *new]
        after = derive_state(challenge, attempts, now)
        costs = self._cost_events(challenge, new, now)
        cost = sum((c.cost_brl for c in costs), _ZERO).quantize(_ZERO)
        outcome = final_outcome(challenge, after)
        suspension = await self._suspension_event(challenge, before, after, new, now)
        reasons: list[JsonValue] = list(after.reason_codes)
        enrollment = (extra or {}).get("face_enrollment")
        if isinstance(enrollment, str):
            reasons.append(enrollment)
        if suspension is not None:
            reasons.append(
                OTP_SUSPENDED_BY_FACE_FAILURE
                if suspension.kind is SuspensionKind.SUSPENDED
                else OTP_RESTORED_BY_FACE
            )
        try:
            await self.journal.record(
                cost_events=costs,
                audit_id=self.id_factory(),
                audit_type=audit_type,
                event_id=challenge.event_id,
                payload={
                    "challenge_id": str(challenge.challenge_id),
                    # Who triggered the provider calls below (SLA measurement, ADR-0030).
                    "context": challenge.context.model_dump(mode="json"),
                    "attempts": [a.model_dump(mode="json") for a in new],
                    "status_before": before.status.value,
                    "status_after": after.status.value,
                    "active_factor": after.active_factor.value,
                    "remaining_attempts": after.remaining_attempts,
                    "final_outcome": outcome.value if outcome else None,
                    "reason_codes": reasons,
                    "otp_suspension": suspension.kind.value if suspension else None,
                    "cost_event_ids": [str(c.cost_event_id) for c in costs],
                    "attempt_cost_brl": str(cost),
                    **(extra or {}),
                },
                timestamp=now,
                attempts=new,
                budgets=await budgets_for(self.consumers, costs),
                suspension=suspension,
            )
        except DuplicateEntryError as exc:
            msg = "another attempt was recorded concurrently; retry with a new key"
            raise ChallengeError("CHALLENGE_CONCURRENT_ATTEMPT", msg) from exc
        if before.status is ChallengeStatus.PENDING and after.status is ChallengeStatus.PASSED:
            await self._release_baseline(challenge, now)
        return _view(challenge, after, last=new[-1], attempt_cost=cost, reasons=reasons)

    async def _release_baseline(self, challenge: Challenge, now: datetime) -> None:
        """Add the decision's held typing sample to the baseline; never raises."""
        if self.baseline is None:
            return
        try:
            async with asyncio.timeout(self.baseline_timeout_ms / 1000):
                await self.baseline.release(challenge.challenge_id, now)
        except Exception:
            logger.exception(
                "could not release the baseline sample of challenge %s", challenge.challenge_id
            )

    async def _otp_suspended(self, subject_id: str) -> bool:
        if self.suspensions is None:
            return False
        return is_suspended(await self.suspensions.otp_suspensions(subject_id))

    async def _suspension_event(
        self,
        challenge: Challenge,
        before: ChallengeState,
        after: ChallengeState,
        new: Sequence[FactorAttempt],
        now: datetime,
    ) -> OtpSuspensionEvent | None:
        """The OTP state change caused by a face challenge that just ended (ADR-0027)."""
        last = new[-1]
        if (
            self.suspensions is None
            or last.kind is not AttemptKind.VERIFY
            or last.factor is not FactorType.FACE_BIOMETRICS
            or before.status is not ChallengeStatus.PENDING
        ):
            return None
        rule = self.policies.current().active.otp_suspension if self.policies else None
        kind = suspension_change(
            use_case=challenge.use_case,
            face_failed=after.status is ChallengeStatus.FAILED,
            face_passed=after.status is ChallengeStatus.PASSED,
            suspended=await self._otp_suspended(challenge.subject_id),
            rule=rule,
        )
        if kind is None:
            return None
        return OtpSuspensionEvent(
            suspension_event_id=self.id_factory(),
            subject_id=challenge.subject_id,
            kind=kind,
            challenge_id=challenge.challenge_id,
            event_id=challenge.event_id,
            occurred_at=now,
        )


def _view(
    challenge: Challenge,
    state: ChallengeState,
    *,
    last: FactorAttempt | None,
    attempt_cost: Decimal,
    reasons: list[JsonValue] | None = None,
) -> dict[str, JsonValue]:
    outcome = final_outcome(challenge, state)
    return {
        "challenge_id": str(challenge.challenge_id),
        "event_id": str(challenge.event_id),
        "status": state.status.value,
        "final_outcome": outcome.value if outcome else None,
        "required_assurance": challenge.required_assurance.name.lower(),
        "active_factor": state.active_factor.value,
        "dispatched": state.dispatched,
        "remaining_attempts": state.remaining_attempts,
        "expires_at": challenge.expires_at.isoformat(),
        "reason_codes": list(state.reason_codes) if reasons is None else reasons,
        "last_attempt": (
            {"kind": last.kind.value, "factor": last.factor.value, "result": last.result.value}
            if last
            else None
        ),
        "attempt_cost_brl": str(attempt_cost),
    }
