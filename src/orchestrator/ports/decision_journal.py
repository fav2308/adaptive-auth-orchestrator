"""Port: records the facts of one decision (cost events + audit entry) as one unit."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import JsonValue

from orchestrator.domain.audit import AuditEntry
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
    ) -> AuditEntry:
        """Append the cost events and the audit entry atomically (all or nothing)."""
        ...
