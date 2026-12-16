"""Port: records the facts of one decision or challenge step as one atomic unit."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import JsonValue

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.cost import CostEvent


class DecisionJournal(Protocol):
    async def record(
        self,
        *,
        cost_events: Sequence[CostEvent],
        audit_id: UUID,
        audit_type: str,
        event_id: UUID,
        payload: dict[str, JsonValue],
        timestamp: datetime,
        challenge: Challenge | None = None,
        attempts: Sequence[FactorAttempt] = (),
    ) -> AuditEntry:
        """Append everything atomically (all or nothing).

        Facts: cost events, the audit entry, and optionally a new challenge and/or challenge
        attempts. Raises ``DuplicateEntryError`` if an id or an attempt ``seq`` is taken.
        """
        ...
