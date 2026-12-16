"""Versioned consumer registry against real Postgres (migration 0004)."""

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
    assert await registry.refresh() == 3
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
