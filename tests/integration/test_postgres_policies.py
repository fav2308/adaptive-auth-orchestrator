"""Policy lifecycle against real Postgres (migration 0006)."""

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.policy_registry_memory import synthetic_policies
from orchestrator.adapters.policy_registry_postgres import (
    PostgresPolicyRegistry,
    PostgresPolicyRepository,
)
from orchestrator.domain.enums import UseCase
from orchestrator.domain.policy import POLICY_V1
from orchestrator.domain.policy_lifecycle import PolicyLifecycleError, PolicyStatus
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration

A, S, D, R = PolicyStatus.ACTIVE, PolicyStatus.SHADOW, PolicyStatus.DRAFT, PolicyStatus.RETIRED


async def _seeded(engine: AsyncEngine) -> PostgresPolicyRepository:
    repo = PostgresPolicyRepository(engine)
    for policy in synthetic_policies():
        assert await repo.register(policy, "po", FIXED_NOW) is True
    return repo


async def test_lifecycle_round_trip_and_snapshot(engine: AsyncEngine) -> None:
    repo = await _seeded(engine)
    assert await repo.register(POLICY_V1, "po", FIXED_NOW) is False
    registry = PostgresPolicyRegistry(repo)
    assert await registry.refresh() == 0
    with pytest.raises(RuntimeError, match="no active policy"):
        registry.current()

    await repo.transition("policy-v1", A, "po", FIXED_NOW)
    await repo.transition("policy-v2", S, "risk-team", FIXED_NOW)
    assert await registry.refresh() == 1
    current = registry.current()
    assert current.active == POLICY_V1  # the JSONB document round-trips exactly
    assert current.shadow is not None
    assert current.shadow.version == "policy-v2"
    assert current.shadow.use_cases[UseCase.PIX].high_value_from_brl is not None

    await repo.transition("policy-v2", A, "po", FIXED_NOW)
    await registry.refresh()
    assert registry.current().active.version == "policy-v2"
    assert registry.current().shadow is None
    assert [(p.version, s) for p, s in await repo.overview()] == [
        ("policy-v1", R),
        ("policy-v2", A),
        ("policy-v3", D),
        ("policy-v4", D),
        ("policy-v5", D),
    ]
    history = await repo.history()
    assert [(t.version, t.from_status, t.to_status) for t in history][-2:] == [
        ("policy-v1", A, R),
        ("policy-v2", S, A),
    ]


async def test_rejected_changes_write_nothing(engine: AsyncEngine) -> None:
    repo = await _seeded(engine)
    await repo.transition("policy-v1", A, "po", FIXED_NOW)
    before = await repo.history()
    with pytest.raises(PolicyLifecycleError):
        await repo.transition("policy-v1", S, "po", FIXED_NOW)
    tampered = POLICY_V1.model_copy(
        update={"use_cases": dict(reversed(list(POLICY_V1.use_cases.items())))}
    )
    assert await repo.register(tampered, "po", FIXED_NOW) is False  # same content, other order
    edited = next(p for p in synthetic_policies() if p.version == "policy-v2").model_copy(
        update={"version": "policy-v1"}
    )
    with pytest.raises(PolicyLifecycleError, match="immutable"):
        await repo.register(edited, "po", FIXED_NOW)
    assert await repo.history() == before


async def test_concurrent_activations_leave_exactly_one_active(engine: AsyncEngine) -> None:
    repo = await _seeded(engine)
    await repo.transition("policy-v1", A, "po", FIXED_NOW)
    results = await asyncio.gather(
        repo.transition("policy-v2", A, "po", FIXED_NOW),
        repo.transition("policy-v2", A, "po", FIXED_NOW),
        return_exceptions=True,
    )
    assert sum(isinstance(r, PolicyLifecycleError) for r in results) == 1
    statuses = [s for _, s in await repo.overview()]
    assert statuses.count(A) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE policy_version SET registered_by = 'x'",
        "DELETE FROM policy_transition",
        "TRUNCATE policy_version CASCADE",
        "UPDATE policy_transition SET to_status = 'active'",
    ],
)
async def test_database_enforces_append_only(engine: AsyncEngine, statement: str) -> None:
    await _seeded(engine)
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement))
