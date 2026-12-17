"""Rolling Pix volume on real Redis (ADR-0028)."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from orchestrator.adapters.pix_volume_redis import RedisPixVolumeStore
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration


async def test_window_sum_idempotence_and_retention(redis_client: Redis) -> None:
    store = RedisPixVolumeStore(redis_client, prefix=f"test:pix:{uuid4()}")
    first, second = uuid4(), uuid4()
    await store.add("s", first, Decimal("100.10"), FIXED_NOW - timedelta(hours=25))
    await store.add("s", second, Decimal("40.05"), FIXED_NOW - timedelta(hours=1))
    await store.add("s", second, Decimal("40.05"), FIXED_NOW - timedelta(hours=1))  # again
    since = FIXED_NOW - timedelta(hours=24)
    assert await store.total("s", since, FIXED_NOW) == Decimal("40.05")
    assert await store.total("s", since - timedelta(hours=2), FIXED_NOW) == Decimal("140.15")
    # The window is (since, until]: a Pix exactly at ``since`` is out.
    assert await store.total("s", FIXED_NOW - timedelta(hours=1), FIXED_NOW) == Decimal(0)
    assert await store.total("other", since, FIXED_NOW) == Decimal(0)

    # Entries older than the retention are dropped on the next add, and the key expires.
    short = RedisPixVolumeStore(
        redis_client, prefix=f"test:pix:{uuid4()}", retention=timedelta(hours=2)
    )
    await short.add("s", uuid4(), Decimal("1.00"), FIXED_NOW - timedelta(hours=5))
    await short.add("s", uuid4(), Decimal("2.00"), FIXED_NOW)
    assert await short.total("s", FIXED_NOW - timedelta(days=1), FIXED_NOW) == Decimal("2.00")
    assert 0 < await redis_client.ttl(short._key("s")) <= 7200


def test_retention_must_be_positive(redis_client: Redis) -> None:
    with pytest.raises(ValueError, match="retention"):
        RedisPixVolumeStore(redis_client, retention=timedelta(0))
