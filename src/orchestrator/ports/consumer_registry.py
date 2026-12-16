"""Port: registry of consumers allowed to call the orchestrator."""

from decimal import Decimal
from typing import Protocol

from orchestrator.domain.consumer import Consumer


class ConsumerRegistry(Protocol):
    async def get(self, consumer_id: str) -> Consumer | None:
        """Return the consumer, or ``None`` if it is not registered."""
        ...

    async def cost_centers(self) -> list[tuple[str, str]]:
        """``(cost_center, business_unit)`` of the active consumers, sorted, no repeats."""
        ...

    async def budget_for(self, cost_center: str) -> Decimal | None:
        """Monthly budget of a cost center (sum of its active consumers), or ``None``."""
        ...
