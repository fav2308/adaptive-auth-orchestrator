"""End-to-end decision against real Postgres and Redis."""

from typing import Any
from uuid import UUID

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.factor_simulators import DEMO_OTP_CODE
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresChallengeStore,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.bootstrap import build_decision_service, build_runtime
from orchestrator.config import Settings
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.enums import FactorType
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


async def test_challenge_flow_persists_in_postgres(
    engine: AsyncEngine, redis_client: Redis
) -> None:
    runtime = build_runtime(
        Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0),
        stores=(
            PostgresAuditLog(engine),
            PostgresCostLedger(engine),
            PostgresDecisionJournal(engine),
            PostgresChallengeStore(engine),
        ),
        idempotency=RedisIdempotencyStore(redis_client),
    )
    event = make_event(device_id="dev-demo-emulator")
    decision: Any = (await runtime.decisions.decide(event)).response
    cid = UUID(decision["challenge_id"])
    await runtime.challenges.dispatch("cards-app", cid, "d1")
    done = await runtime.challenges.verify(
        "cards-app", cid, FactorType.OTP_WHATSAPP, DEMO_OTP_CODE, "v1"
    )
    assert done.response["final_outcome"] == "allow"
    items = [c.item for c in await PostgresCostLedger(engine).for_event(event.event_id)]
    assert sorted(items) == ["bureau_check", "device_lookup", "otp_whatsapp"]
    audit = await PostgresAuditLog(engine).read()
    assert [e.type for e in audit] == ["decision", "challenge_dispatch", "challenge_verify"]
    assert verify_chain(audit)
    store = PostgresChallengeStore(engine)
    stored = await store.get(cid)
    assert stored is not None
    assert stored.event_id == event.event_id
    assert stored.context == event.context
    assert [(a.kind.value, a.result.value) for a in await store.attempts(cid)] == [
        ("dispatch", "sent"),
        ("verify", "passed"),
    ]
