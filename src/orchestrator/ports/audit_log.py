"""Port: append-only audit log. No update or delete operations exist by design."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import JsonValue

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.decision_search import DecisionQuery


class AuditLog(Protocol):
    async def append(
        self,
        *,
        audit_id: UUID,
        type: str,
        event_id: UUID,
        payload: dict[str, JsonValue],
        timestamp: datetime,
    ) -> AuditEntry:
        """Chain and store a new entry atomically; raise ``DuplicateEntryError`` on reuse."""
        ...

    async def for_event(self, event_id: UUID) -> tuple[AuditEntry, ...]: ...

    async def read(self, from_sequence: int = 1, limit: int = 1000) -> tuple[AuditEntry, ...]: ...

    async def recent(self, limit: int = 50, type: str | None = None) -> tuple[AuditEntry, ...]:
        """Most recent entries first, optionally only of one ``type``."""
        ...

    async def for_subject(
        self, subject_id: str, *, type: str = "decision", limit: int = 50
    ) -> tuple[AuditEntry, ...]:
        """Most recent entries of ``type`` whose event is of ``subject_id`` (ADR-0044)."""
        ...

    async def decisions(
        self, query: DecisionQuery, *, before: int | None = None, limit: int = 50
    ) -> tuple[AuditEntry, ...]:
        """Decision entries matching ``query`` with a sequence below ``before``, most recent
        first (ADR-0045)."""
        ...

    async def outcome_counts(self, since: datetime, until: datetime) -> dict[str, int]:
        """Decisions per outcome with a timestamp in ``[since, until)`` (ADR-0046)."""
        ...

    async def passed_challenges(self, since: datetime, until: datetime) -> int:
        """Challenges that passed in ``[since, until)``: the entries that moved a challenge
        from ``pending`` to ``passed`` (ADR-0046)."""
        ...
