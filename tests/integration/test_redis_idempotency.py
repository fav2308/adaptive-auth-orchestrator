import pytest
from redis.asyncio import Redis

from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.domain.idempotency import IdempotencyConflictError, request_fingerprint

pytestmark = pytest.mark.integration


async def test_redis_store_against_real_server(redis_client: Redis) -> None:
    store = RedisIdempotencyStore(redis_client)
    fp = request_fingerprint({"a": 1})
    assert await store.reserve("c1", "k", fp) is None
    with pytest.raises(IdempotencyConflictError):
        await store.reserve("c1", "k", fp)
    await store.complete("c1", "k", {"outcome": "allow"})
    assert await store.reserve("c1", "k", fp) == {"outcome": "allow"}
