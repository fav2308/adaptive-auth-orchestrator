"""Port: append-only ledger of cost events (FR-8). No update or delete by design."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from orchestrator.domain.cost import CostEvent, CostSummaryRow


class CostLedger(Protocol):
    async def append(self, events: Sequence[CostEvent]) -> None:
        """Store all events or none; raise ``DuplicateEntryError`` if any id exists."""
        ...

    async def for_event(self, event_id: UUID) -> tuple[CostEvent, ...]:
        """Cost events triggered by one auth event."""
        ...

    async def summary(self) -> tuple[CostSummaryRow, ...]:
        """Totals per cost center and item, ordered by cost center then item."""
        ...
