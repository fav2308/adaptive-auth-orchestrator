"""Port: read side of step-up challenges and their append-only attempts.

Writes go through :class:`~orchestrator.ports.decision_journal.DecisionJournal`, so a
challenge (or an attempt) is stored atomically with its cost events and audit entry.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from orchestrator.domain.challenge import Challenge, FactorAttempt


class ChallengeStore(Protocol):
    async def get(self, challenge_id: UUID) -> Challenge | None: ...

    async def attempts(self, challenge_id: UUID) -> Sequence[FactorAttempt]:
        """Attempts of the challenge ordered by ``seq`` (empty if none)."""
        ...
