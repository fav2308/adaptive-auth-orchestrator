from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMERS,
    InMemoryConsumerRegistry,
    load_consumer_file,
    synthetic_registry,
)
from orchestrator.domain.consumer import Consumer
from orchestrator.domain.enums import AssuranceLevel, UseCase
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


def test_synthetic_registry_comes_from_the_packaged_file() -> None:
    ids = {c.consumer_id for c in SYNTHETIC_CONSUMERS}
    assert ids == {"cards-app", "pix-app", "registry-app", "bank-app", "risk-platform"}
    assert all(c.approved_by == "repository" and c.version == 1 for c in SYNTHETIC_CONSUMERS)


async def test_bank_app_is_the_only_demo_consumer() -> None:
    """ADR-0052, open question 13: the simulated bank app's synthetic registry entry."""
    bank = await synthetic_registry().get("bank-app")
    assert bank is not None
    assert (bank.cost_center, bank.business_unit) == ("CC-5500", "digital-bank")
    assert bank.monthly_budget_brl == Decimal("2000.00")
    assert bank.allowed_use_cases == frozenset(UseCase)
    assert bank.demo is True
    assert bank.policy_overrides == {}
    assert [c.consumer_id for c in SYNTHETIC_CONSUMERS if c.demo] == ["bank-app"]


async def test_add_appends_a_version_only_when_data_changes() -> None:
    registry = InMemoryConsumerRegistry()
    first = registry.add(SYNTHETIC_CONSUMERS[0])
    assert first is not None
    assert first.version == 1
    assert registry.add(SYNTHETIC_CONSUMERS[0]) is None
    changed = registry.add(SYNTHETIC_CONSUMERS[0].model_copy(update={"active": False}))
    assert changed is not None
    assert changed.version == 2
    assert (await registry.get(first.consumer_id)) == changed
    assert registry.consumers == (changed,)


def test_load_file_with_overrides_and_validation(tmp_path: Path) -> None:
    path = tmp_path / "c.toml"
    path.write_text(
        '[[consumers]]\nconsumer_id = "x"\ncost_center = "CC-1"\nbusiness_unit = "bu"\n'
        'allowed_use_cases = ["pix"]\nmonthly_budget_brl = "10.00"\n'
        '[consumers.policy_overrides.pix]\nmin_assurance = "high"\ndeny_from_score = 70\n'
    )
    (consumer,) = load_consumer_file(path, "po")
    override = consumer.override_for(UseCase.PIX)
    assert override is not None
    assert (override.min_assurance, override.deny_from_score) == (AssuranceLevel.HIGH, 70)
    assert consumer.approved_by == "po"

    path.write_text(path.read_text() + path.read_text().split("[consumers.policy")[0])
    with pytest.raises(ValueError, match="duplicate consumer_id"):
        load_consumer_file(path, "po")


async def test_postgres_registry_serves_snapshot_and_survives_failed_refresh() -> None:
    import asyncio

    from orchestrator.adapters.consumer_registry_postgres import PostgresConsumerRegistry

    class _Repo:
        def __init__(self) -> None:
            self.items: list[Consumer] = []
            self.fail = False

        async def latest(self) -> list[Consumer]:
            if self.fail:
                raise ConnectionError("db down")
            return list(self.items)

    repo = _Repo()
    registry = PostgresConsumerRegistry(repo)  # type: ignore[arg-type]
    assert await registry.refresh() == 0
    assert await registry.get("cards-app") is None
    repo.items = [SYNTHETIC_CONSUMERS[0]]
    repo.fail = True
    task = asyncio.create_task(registry.refresh_forever(0.001))
    await asyncio.sleep(0.02)
    repo.fail = False
    await asyncio.sleep(0.02)
    task.cancel()
    assert await registry.get("cards-app") == SYNTHETIC_CONSUMERS[0]


async def test_postgres_api_key_store_serves_snapshot() -> None:
    import asyncio

    from orchestrator.adapters.api_keys_memory import demo_api_key_records
    from orchestrator.adapters.api_keys_postgres import PostgresApiKeyStore

    class _Repo:
        fail = False

        async def all(self) -> list[Any]:
            if self.fail:
                raise ConnectionError("db down")
            return demo_api_key_records()

    repo = _Repo()
    store = PostgresApiKeyStore(repo)  # type: ignore[arg-type]
    assert await store.find("democards") is None
    assert await store.refresh() == 4
    repo.fail = True
    task = asyncio.create_task(store.refresh_forever(0.001))
    await asyncio.sleep(0.02)
    task.cancel()
    found = await store.find("democards")
    assert found is not None
    assert found.consumer_id == "cards-app"


async def test_budget_of_a_cost_center_sums_its_active_consumers() -> None:
    from decimal import Decimal

    from orchestrator.adapters.consumer_registry_memory import (
        SYNTHETIC_CONSUMERS,
        InMemoryConsumerRegistry,
    )

    cards = SYNTHETIC_CONSUMERS[0]
    sibling = cards.model_copy(update={"consumer_id": "cards-web", "monthly_budget_brl": 5})
    retired = cards.model_copy(update={"consumer_id": "cards-old", "active": False})
    registry = InMemoryConsumerRegistry([cards, sibling, retired])
    assert await registry.budget_for("CC-4120") == cards.monthly_budget_brl + Decimal(5)
    assert await registry.budget_for("CC-0000") is None
