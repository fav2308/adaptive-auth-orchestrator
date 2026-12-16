"""In-memory, append-only challenge store (local runs and unit tests)."""

from collections.abc import Sequence
from uuid import UUID

from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.otp_suspension import OtpSuspensionEvent


class InMemoryChallengeStore:
    def __init__(self) -> None:
        self._challenges: dict[UUID, Challenge] = {}
        self._attempts: dict[UUID, list[FactorAttempt]] = {}
        self._suspensions: dict[str, list[OtpSuspensionEvent]] = {}
        self._suspension_ids: set[UUID] = set()

    async def get(self, challenge_id: UUID) -> Challenge | None:
        return self._challenges.get(challenge_id)

    async def attempts(self, challenge_id: UUID) -> Sequence[FactorAttempt]:
        return tuple(self._attempts.get(challenge_id, ()))

    async def otp_suspensions(self, subject_id: str) -> Sequence[OtpSuspensionEvent]:
        return tuple(self._suspensions.get(subject_id, ()))

    def check_writable(
        self,
        challenge: Challenge | None,
        attempts: Sequence[FactorAttempt],
        suspension: OtpSuspensionEvent | None = None,
    ) -> None:
        """Raise ``DuplicateEntryError`` if the write would break append-only rules.

        ``seq`` must be exactly the next free number, which also rejects a concurrent
        writer that derived the same state (optimistic concurrency).
        """
        if challenge is not None and challenge.challenge_id in self._challenges:
            msg = f"challenge {challenge.challenge_id} already exists"
            raise DuplicateEntryError(msg)
        next_seq: dict[UUID, int] = {}
        for attempt in attempts:
            cid = attempt.challenge_id
            known = cid in self._challenges or (
                challenge is not None and challenge.challenge_id == cid
            )
            if not known:
                msg = f"attempt for unknown challenge {cid}"
                raise DuplicateEntryError(msg)
            expected = next_seq.get(cid, len(self._attempts.get(cid, ())) + 1)
            if attempt.seq != expected:
                msg = f"attempt seq {attempt.seq} of challenge {cid} is taken or out of order"
                raise DuplicateEntryError(msg)
            next_seq[cid] = expected + 1
        if suspension is not None and suspension.suspension_event_id in self._suspension_ids:
            msg = f"suspension event {suspension.suspension_event_id} already exists"
            raise DuplicateEntryError(msg)

    def write(
        self,
        challenge: Challenge | None,
        attempts: Sequence[FactorAttempt],
        suspension: OtpSuspensionEvent | None = None,
    ) -> None:
        """Append after :meth:`check_writable` succeeded (same event-loop step)."""
        if challenge is not None:
            self._challenges[challenge.challenge_id] = challenge
        for attempt in attempts:
            self._attempts.setdefault(attempt.challenge_id, []).append(attempt)
        if suspension is not None:
            self._suspension_ids.add(suspension.suspension_event_id)
            self._suspensions.setdefault(suspension.subject_id, []).append(suspension)
