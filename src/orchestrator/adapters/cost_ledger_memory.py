"""In-memory append-only cost ledger."""

import asyncio
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.cost import CostEvent, CostSummaryRow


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

    async def summary(self) -> tuple[CostSummaryRow, ...]:
        totals: dict[tuple[str, str, str, str], tuple[int, Decimal]] = {}
        for e in self._events:
            key = (e.context.cost_center, e.context.business_unit, e.category.value, e.item)
            count, total = totals.get(key, (0, Decimal(0)))
            totals[key] = (count + 1, total + e.cost_brl)
        return tuple(
            CostSummaryRow(
                cost_center=cc,
                business_unit=bu,
                category=category,
                item=item,
                events=count,
                total_brl=total,
            )
            for (cc, bu, category, item), (count, total) in sorted(totals.items())
        )
