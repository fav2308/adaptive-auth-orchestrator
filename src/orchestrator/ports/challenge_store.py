"""Port: read side of step-up challenges and their append-only attempts.

Writes go through :class:`~orchestrator.ports.decision_journal.DecisionJournal`, so a
challenge (or an attempt) is stored atomically with its cost events and audit entry.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.otp_suspension import OtpSuspensionEvent


class ChallengeStore(Protocol):
    async def get(self, challenge_id: UUID) -> Challenge | None: ...

    async def attempts(self, challenge_id: UUID) -> Sequence[FactorAttempt]:
        """Attempts of the challenge ordered by ``seq`` (empty if none)."""
        ...

    async def otp_suspensions(self, subject_id: str) -> Sequence[OtpSuspensionEvent]:
        """The subject's OTP suspension events, oldest first (ADR-0027)."""
        ...


class OtpSuspensionStore(Protocol):
    """Read side of the append-only OTP suspension log (ADR-0027); writes go through the journal."""

    async def otp_suspensions(self, subject_id: str) -> Sequence[OtpSuspensionEvent]:
        """The subject's suspension events, oldest first (empty if none)."""
        ...
