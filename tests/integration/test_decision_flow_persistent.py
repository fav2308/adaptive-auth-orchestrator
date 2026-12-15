"""End-to-end decision against real Postgres and Redis."""

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.bootstrap import build_decision_service
from orchestrator.config import Settings
from orchestrator.domain.audit import verify_chain
from tests.factories import make_event

pytestmark = pytest.mark.integration


async def test_decision_persists_and_replays(engine: AsyncEngine, redis_client: Redis) -> None:
    service = build_decision_service(
        Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0),
        journal=PostgresDecisionJournal(engine),
        idempotency=RedisIdempotencyStore(redis_client),
    )
    event = make_event()
    first = await service.decide(event)
    second = await service.decide(event)
    assert second.replayed
    assert second.response == first.response
    assert len(await PostgresCostLedger(engine).for_event(event.event_id)) == 2
    audit = await PostgresAuditLog(engine).read()
    assert len(audit) == 1
    assert verify_chain(audit)
