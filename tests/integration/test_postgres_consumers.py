"""Versioned consumer registry against real Postgres (migrations 0004 and 0020)."""

import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.consumer_registry_postgres import (
    PostgresConsumerRegistry,
    PostgresConsumerRepository,
)
from orchestrator.domain.consumer import ConsumerPolicyOverride
from orchestrator.domain.enums import AssuranceLevel, UseCase
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration

CARDS = SYNTHETIC_CONSUMERS[0]


async def test_versions_round_trip_with_overrides(engine: AsyncEngine) -> None:
    repo = PostgresConsumerRepository(engine)
    for consumer in SYNTHETIC_CONSUMERS:
        assert await repo.add(consumer, FIXED_NOW) is not None
    assert await repo.add(CARDS, FIXED_NOW) is None  # unchanged

    stricter = CARDS.model_copy(
        update={
            "approved_by": "risk-team",
            "policy_overrides": {
                UseCase.CREDIT_REQUEST: ConsumerPolicyOverride(
                    min_assurance=AssuranceLevel.HIGH, deny_from_score=90
                )
            },
        }
    )
    v2 = await repo.add(stricter, FIXED_NOW)
    assert v2 is not None
    assert v2.version == 2

    registry = PostgresConsumerRegistry(repo)
    assert await registry.refresh() == len(SYNTHETIC_CONSUMERS)
    current = await registry.get("cards-app")
    assert current == v2
    assert current.override_for(UseCase.CREDIT_REQUEST) == ConsumerPolicyOverride(
        min_assurance=AssuranceLevel.HIGH, deny_from_score=90
    )
    history = await repo.history("cards-app")
    assert [(c.version, c.approved_by) for c in history] == [(1, "repository"), (2, "risk-team")]


async def test_concurrent_loaders_number_versions_without_gaps(engine: AsyncEngine) -> None:
    repo = PostgresConsumerRepository(engine)
    await repo.add(CARDS, FIXED_NOW)
    changes = [
        CARDS.model_copy(update={"monthly_budget_brl": Decimal(b)}) for b in ("1", "2", "3", "4")
    ]
    await asyncio.gather(*(repo.add(c, FIXED_NOW) for c in changes))
    assert [c.version for c in await repo.history("cards-app")] == [1, 2, 3, 4, 5]


async def test_demo_flag_round_trips_and_defaults_to_false(engine: AsyncEngine) -> None:
    """ADR-0052: ``bank-app`` is a demo consumer; rows written before 0020 read as not demo."""
    repo = PostgresConsumerRepository(engine)
    async with engine.begin() as conn:  # a row as written before the column existed
        await conn.execute(
            text(
                "INSERT INTO consumer_version (consumer_id, version, cost_center, business_unit, "
                "allowed_use_cases, monthly_budget_brl, active, policy_overrides, approved_by, "
                "loaded_at) VALUES ('cards-app', 1, 'CC-4120', 'cards', "
                "'[\"credit_request\", \"login\"]', 50000, true, '{}', 'repository', now())"
            )
        )
    bank = next(c for c in SYNTHETIC_CONSUMERS if c.consumer_id == "bank-app")
    assert await repo.add(bank, FIXED_NOW) is not None
    assert await repo.add(CARDS, FIXED_NOW) is None  # demo = false is the same data
    registry = PostgresConsumerRegistry(repo)
    await registry.refresh()
    loaded = await registry.get("bank-app")
    assert loaded is not None
    assert loaded.demo is True
    cards = await registry.get("cards-app")
    assert cards is not None
    assert cards.demo is False
    flipped = await repo.add(bank.model_copy(update={"demo": False}), FIXED_NOW)
    assert flipped is not None
    assert (flipped.version, flipped.demo) == (2, False)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE consumer_version SET active = false",
        "DELETE FROM consumer_version",
        "TRUNCATE consumer_version",
    ],
)
async def test_database_enforces_append_only(engine: AsyncEngine, statement: str) -> None:
    await PostgresConsumerRepository(engine).add(CARDS, FIXED_NOW)
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement))
