"""Port: append-only audit log. No update or delete operations exist by design."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import JsonValue

from orchestrator.domain.audit import AuditEntry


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
