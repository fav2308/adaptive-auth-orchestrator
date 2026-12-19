"""Port: append-only ledger of cost events (FR-8). No update or delete by design."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from orchestrator.domain.budget import BudgetAlert
from orchestrator.domain.cost import CostEvent, CostSummaryRow
from orchestrator.domain.cost_series import DailyCost
from orchestrator.domain.showback import ShowbackLine


class CostLedger(Protocol):
    async def append(self, events: Sequence[CostEvent]) -> None:
        """Store all events or none; raise ``DuplicateEntryError`` if any id exists."""
        ...

    async def for_event(self, event_id: UUID) -> tuple[CostEvent, ...]:
        """Cost events triggered by one auth event."""
        ...

    async def by_ids(self, ids: Sequence[UUID]) -> tuple[CostEvent, ...]:
        """The stored cost events with these ids (unknown ids are skipped), in any order."""
        ...

    async def summary(self) -> tuple[CostSummaryRow, ...]:
        """Totals per cost center and item, ordered by cost center then item."""
        ...

    async def spend_by_cost_center(self, period: str) -> dict[str, Decimal]:
        """Spend of each cost center in a budget month (``YYYY-MM``)."""
        ...

    async def showback(self, cost_center: str, period: str) -> tuple[ShowbackLine, ...]:
        """Lines of one cost center in a budget month, ordered by consumer, use case, item."""
        ...

    async def budget_alerts(self, period: str | None = None) -> tuple[BudgetAlert, ...]:
        """Budget alerts raised (all months, or one), oldest first."""
        ...

    async def daily_spend(self, period: str) -> dict[date, Decimal]:
        """Spend of every cost center per calendar day (Brasília) of a budget month; days
        without spend are absent (ADR-0046)."""
        ...

    async def daily_costs(self, period: str) -> tuple[DailyCost, ...]:
        """Cost events of a budget month grouped per Brasília day, cost center, category, item
        and provider, ordered by those keys (ADR-0047)."""
        ...
