"""Feature store against real Redis (ADR-0015)."""

from datetime import timedelta

import pytest
from redis.asyncio import Redis

from orchestrator.adapters.feature_store_redis import RedisFeatureStore
from orchestrator.domain.features import FeatureSnapshot
from tests.unit.domain.test_features import AS_OF, device, subject

pytestmark = pytest.mark.integration


async def test_load_read_and_expire(redis_client: Redis) -> None:
    store = RedisFeatureStore(redis_client, ttl=timedelta(seconds=60), prefix="it-features")
    snapshot = FeatureSnapshot(
        as_of=AS_OF,
        subjects=tuple(subject(subject_id=f"subj-{i}") for i in range(1500)),
        devices=(device(),),
    )
    assert await store.load(snapshot) == 1501
    assert await store.subject("subj-1499") == subject(subject_id="subj-1499")
    assert await store.device("dev-1") == device()
    ttl = await redis_client.ttl("it-features:features-v1:subject:subj-0")
    assert 0 < ttl <= 60
    await redis_client.delete("it-features:features-v1:subject:subj-0")
    assert await store.subject("subj-0") is None
