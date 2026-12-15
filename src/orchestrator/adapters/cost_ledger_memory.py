"""In-memory append-only cost ledger."""

import asyncio
from collections.abc import Sequence
from uuid import UUID

from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.cost import CostEvent


class InMemoryCostLedger:
    def __init__(self) -> None:
        self._events: list[CostEvent] = []
        self._ids: set[UUID] = set()
        self._lock = asyncio.Lock()

    async def append(self, events: Sequence[CostEvent]) -> None:
        async with self._lock:
            new_ids = [e.cost_event_id for e in events]
            if len(new_ids) != len(set(new_ids)) or self._ids.intersection(new_ids):
                msg = "cost_event_id already recorded; cost events are append-only"
                raise DuplicateEntryError(msg)
            self._events.extend(events)
            self._ids.update(new_ids)

    async def for_event(self, event_id: UUID) -> tuple[CostEvent, ...]:
        return tuple(e for e in self._events if e.triggered_by_event_id == event_id)
