"""Cadence baseline and Pix count on real Redis (ADR-0052 §4)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis

from orchestrator.adapters.behavior_baseline_redis import RedisBehaviorBaselineStore
from orchestrator.adapters.pix_volume_redis import RedisPixVolumeStore
from orchestrator.domain.app_signals import TypedField

pytestmark = pytest.mark.integration

PASSWORD = TypedField.PASSWORD


async def test_last_n_idempotence_ttl_hold_and_erase(redis_client: Redis) -> None:
    prefix = f"test:baseline:{uuid4()}"
    store = RedisBehaviorBaselineStore(redis_client, prefix=prefix, size=3)
    now = datetime.now(UTC)
    for i in range(5):
        await store.add("c1", PASSWORD, UUID(int=i + 1), 100 + i, now + timedelta(seconds=i))
    await store.add("c1", PASSWORD, UUID(int=5), 104, now + timedelta(seconds=9))  # again
    assert await store.samples("c1", PASSWORD) == (102, 103, 104)
    assert 0 < await redis_client.ttl(f"{prefix}:c1:password") <= 90 * 86400
    assert 0 < await redis_client.ttl(f"{prefix}:c1:password:means") <= 90 * 86400
    await store.add("c1", PASSWORD, UUID(int=5), 999, now + timedelta(seconds=10))  # new mean
    assert await store.samples("c1", PASSWORD) == (102, 103, 104)

    held = uuid4()
    await store.hold(held, "c1", PASSWORD, 150, now + timedelta(minutes=5))
    assert await store.release(held, now + timedelta(seconds=20)) is True
    assert await store.release(held, now + timedelta(seconds=21)) is False
    assert await store.samples("c1", PASSWORD) == (103, 104, 150)

    late = uuid4()
    await store.hold(late, "c1", PASSWORD, 160, now + timedelta(minutes=5))
    await store.erase("c1")
    assert await store.samples("c1", PASSWORD) == ()
    assert await store.release(late, now + timedelta(seconds=30)) is False
    assert await store.samples("c1", PASSWORD) == ()


async def test_pix_count(redis_client: Redis) -> None:
    store = RedisPixVolumeStore(redis_client, prefix=f"test:pix:{uuid4()}")
    now = datetime.now(UTC)
    for minutes in (90, 30, 10):
        await store.add("s", uuid4(), Decimal("5.00"), now - timedelta(minutes=minutes))
    assert await store.count("s", now - timedelta(hours=1), now) == 2
