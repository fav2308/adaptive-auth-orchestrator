import pytest

from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMERS,
    InMemoryConsumerRegistry,
    synthetic_registry,
)
from orchestrator.ports.consumer_registry import ConsumerRegistry


async def test_returns_registered_consumer() -> None:
    registry: ConsumerRegistry = synthetic_registry()
    consumer = await registry.get("cards-app")
    assert consumer is not None
    assert consumer.cost_center == "CC-4120"


async def test_returns_none_for_unknown_consumer() -> None:
    assert await synthetic_registry().get("ghost") is None


def test_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        InMemoryConsumerRegistry([SYNTHETIC_CONSUMERS[0], SYNTHETIC_CONSUMERS[0]])
