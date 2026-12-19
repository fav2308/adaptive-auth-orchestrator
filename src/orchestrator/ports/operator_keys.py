"""Port: lookup of operator keys by their public id (ADR-0038)."""

from typing import Protocol

from orchestrator.domain.operator import OperatorKey


class OperatorKeyStore(Protocol):
    async def find(self, key_id: str) -> OperatorKey | None: ...
