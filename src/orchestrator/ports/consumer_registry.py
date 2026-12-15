"""Port: registry of consumers allowed to call the orchestrator."""

from typing import Protocol

from orchestrator.domain.consumer import Consumer


class ConsumerRegistry(Protocol):
    async def get(self, consumer_id: str) -> Consumer | None:
        """Return the consumer, or ``None`` if it is not registered."""
        ...
