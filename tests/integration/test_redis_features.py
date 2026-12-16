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
    ttl = await redis_client.ttl("it-features:features-v2:subject:subj-0")
    assert 0 < ttl <= 60
    await redis_client.delete("it-features:features-v2:subject:subj-0")
    assert await store.subject("subj-0") is None


async def test_decision_reads_features_for_the_shadow_scorer(redis_client: Redis) -> None:
    from tests.factories import make_event
    from tests.unit.application.test_decision_service import _service

    event = make_event()
    store = RedisFeatureStore(redis_client, prefix="it-shadow")
    await store.load(
        FeatureSnapshot(
            as_of=AS_OF,
            subjects=(subject(subject_id=event.subject_id),),
            devices=(device(device_id=event.device_id, distinct_subjects_30d=9),),
        )
    )
    # Generous timeout: CI runners can be slow; the unit tests cover the timeout path.
    service = _service(feature_store=store, feature_timeout_ms=1000)
    result = await service.decide(event)
    assert result.response["scorer_version"] == "rules-v1"
    (entry,) = await service.audit.for_event(event.event_id)
    v2 = entry.payload["shadow_score"]
    assert isinstance(v2, dict)
    assert v2["features_available"] is True
    assert "DEVICE_SHARED_30D" in (v2["reason_codes"] or [])  # type: ignore[operator]
