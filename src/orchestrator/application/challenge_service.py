"""Challenge use cases: send the factor, verify the user's answer, read the state (FR-6, FR-7).

Runs after a ``step_up`` decision, outside the decision's 300 ms budget. Every step is
recorded atomically through the journal: the new attempts, the factor cost events (only for
effective results) and one audit entry linked to the decision's event.

Answers (OTP code, password, biometric capture reference) are never stored, logged or
included in the idempotency fingerprint.

Only one dispatch or verification runs per challenge at a time (``locks``, shared across
processes when Redis is configured). Without it, two concurrent requests would both call the
provider, which bills both, while only one attempt and cost event could be recorded.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TypeVar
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
    FactorAttempt,
    derive_state,
    ensure_can_dispatch,
    ensure_can_verify,
    final_outcome,
)
from orchestrator.domain.consumer import ConsumerRejection
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory, FactorType
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.factors import (
    FACTOR_CATALOG_V1,
    FactorSpec,
    NoEligibleFactorError,
    select_factor,
)
from orchestrator.domain.idempotency import IdempotencyConflictError
from orchestrator.ports.challenge_store import ChallengeStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.factors import (
    BiometricsProvider,
    OtpProvider,
    TransactionalPasswordVerifier,
)
from orchestrator.ports.idempotency import IdempotencyStore
from orchestrator.ports.price_catalog import PriceCatalog
from orchestrator.ports.providers import ProviderError

T = TypeVar("T")
_ZERO = Decimal("0.0000")
#: Lock scope in the lock store; ``:`` cannot appear in a consumer_id (Identifier).
_LOCK_SCOPE = "challenge:lock"
#: A held lock expires after this, so a crashed worker cannot block a challenge for long.
LOCK_TTL = timedelta(seconds=30)


class _ProviderUnavailableError(Exception):
    """The provider failed or timed out (as opposed to the user answering wrong)."""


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
        factor = state.active_factor
        seq = state.next_seq
        while True:
            attempt = await self._send(challenge, factor, seq, now)
            new.append(attempt)
            seq += 1
            if attempt.result is AttemptResult.SENT:
                break
            unavailable.add(factor)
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
                break
            factor = choice.spec.factor
            new.append(
                self._attempt(
                    challenge, seq, AttemptKind.FALLBACK, factor, AttemptResult.SWITCHED, now
                )
            )
            seq += 1
            if factor not in REQUIRES_DISPATCH:
                break
        return await self._record(challenge, state, new, now, audit_type="challenge_dispatch")

    async def _verify(
        self, challenge: Challenge, factor: FactorType, answer: str
    ) -> dict[str, JsonValue]:
        now = self.clock()
        state = await self._state(challenge, now)
        ensure_can_verify(state, factor)

        reference: str | None = None
        extra: dict[str, JsonValue] = {}
        try:
            if factor in REQUIRES_DISPATCH:
                if state.dispatch_reference is None:  # pragma: no cover - ensure_can_verify
                    raise ChallengeError("CHALLENGE_NOT_DISPATCHED", "no delivered code")
                reference = state.dispatch_reference
                passed = await self._call(self.otp.verify(reference, answer))
            elif factor is FactorType.FACE_BIOMETRICS:
                bio = await self._call(self.biometrics.verify(challenge.subject_id, answer))
                passed, reference = bio.passed, bio.provider_reference
                extra["liveness_score"] = bio.liveness_score
            else:
                passed = await self._call(self.password.verify(challenge.subject_id, answer))
            result = AttemptResult.PASSED if passed else AttemptResult.REJECTED
        except _ProviderUnavailableError:
            result = AttemptResult.PROVIDER_ERROR

        attempt = self._attempt(
            challenge, state.next_seq, AttemptKind.VERIFY, factor, result, now, reference
        )
        return await self._record(
            challenge, state, [attempt], now, audit_type="challenge_verify", extra=extra
        )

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

    async def _call(self, call: Awaitable[T]) -> T:
        try:
            return await asyncio.wait_for(call, timeout=self.timeout_ms / 1000)
        except (ProviderError, TimeoutError) as exc:
            raise _ProviderUnavailableError from exc

    async def _send(
        self, challenge: Challenge, factor: FactorType, seq: int, now: datetime
    ) -> FactorAttempt:
        try:
            sent = await self._call(
                self.otp.send(factor, challenge.challenge_id, challenge.subject_id, seq)
            )
        except _ProviderUnavailableError:
            return self._attempt(
                challenge, seq, AttemptKind.DISPATCH, factor, AttemptResult.DELIVERY_FAILED, now
            )
        return self._attempt(
            challenge,
            seq,
            AttemptKind.DISPATCH,
            factor,
            AttemptResult.SENT,
            now,
            sent.provider_reference,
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
    ) -> FactorAttempt:
        return FactorAttempt(
            challenge_id=challenge.challenge_id,
            seq=seq,
            kind=kind,
            factor=factor,
            result=result,
            occurred_at=now,
            provider_reference=reference,
        )

    def _spec(self, factor: FactorType) -> FactorSpec:
        return next(s for s in self.factor_catalog if s.factor is factor)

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
        try:
            await self.journal.record(
                cost_events=costs,
                audit_id=self.id_factory(),
                audit_type=audit_type,
                event_id=challenge.event_id,
                payload={
                    "challenge_id": str(challenge.challenge_id),
                    "attempts": [a.model_dump(mode="json") for a in new],
                    "status_before": before.status.value,
                    "status_after": after.status.value,
                    "active_factor": after.active_factor.value,
                    "remaining_attempts": after.remaining_attempts,
                    "final_outcome": outcome.value if outcome else None,
                    "reason_codes": list(after.reason_codes),
                    "cost_event_ids": [str(c.cost_event_id) for c in costs],
                    "attempt_cost_brl": str(cost),
                    **(extra or {}),
                },
                timestamp=now,
                attempts=new,
                budgets=await budgets_for(self.consumers, costs),
            )
        except DuplicateEntryError as exc:
            msg = "another attempt was recorded concurrently; retry with a new key"
            raise ChallengeError("CHALLENGE_CONCURRENT_ATTEMPT", msg) from exc
        return _view(challenge, after, last=new[-1], attempt_cost=cost)


def _view(
    challenge: Challenge,
    state: ChallengeState,
    *,
    last: FactorAttempt | None,
    attempt_cost: Decimal,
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
        "reason_codes": list(state.reason_codes),
        "last_attempt": (
            {"kind": last.kind.value, "factor": last.factor.value, "result": last.result.value}
            if last
            else None
        ),
        "attempt_cost_brl": str(attempt_cost),
    }
