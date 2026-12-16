import logging
from datetime import timedelta

import pytest
from fakeredis import FakeAsyncRedis

from orchestrator.adapters.feature_store_memory import InMemoryFeatureStore
from orchestrator.adapters.feature_store_redis import RedisFeatureStore
from orchestrator.domain.features import FeatureSnapshot
from orchestrator.ports.features import FeatureStore, FeatureWriter
from tests.unit.domain.test_features import AS_OF, device, subject

SNAPSHOT = FeatureSnapshot(
    as_of=AS_OF,
    subjects=(subject(), subject(subject_id="subj-2")),
    devices=(device(),),
)


@pytest.fixture(params=["memory", "redis"])
def store(request: pytest.FixtureRequest) -> InMemoryFeatureStore | RedisFeatureStore:
    if request.param == "memory":
        return InMemoryFeatureStore()
    return RedisFeatureStore(FakeAsyncRedis(), ttl=timedelta(hours=1))


async def test_load_and_read(store: InMemoryFeatureStore | RedisFeatureStore) -> None:
    reader: FeatureStore = store
    writer: FeatureWriter = store
    assert await reader.subject("subj-1") is None
    assert await writer.load(SNAPSHOT) == 3
    assert await store.subject("subj-1") == subject()
    assert await store.subject("subj-2") == subject(subject_id="subj-2")
    assert await store.device("dev-1") == device()
    assert await store.device("subj-1") is None  # kinds do not mix
    assert await store.subject("unknown") is None


async def test_redis_keys_are_versioned_and_expire() -> None:
    client = FakeAsyncRedis()
    store = RedisFeatureStore(client, ttl=timedelta(hours=2), prefix="t")
    await store.load(SNAPSHOT)
    assert sorted(k.decode() for k in await client.keys("*")) == [
        "t:features-v1:device:dev-1",
        "t:features-v1:subject:subj-1",
        "t:features-v1:subject:subj-2",
    ]
    assert 7000 < await client.ttl("t:features-v1:subject:subj-1") <= 7200
    other = RedisFeatureStore(client, prefix="t", version="features-v2")
    assert await other.subject("subj-1") is None
    with pytest.raises(ValueError, match="this store serves features-v2"):
        await other.load(SNAPSHOT)


async def test_redis_loads_in_batches() -> None:
    client = FakeAsyncRedis()
    many = FeatureSnapshot(
        as_of=AS_OF, subjects=tuple(subject(subject_id=f"s-{i}") for i in range(2500)), devices=()
    )
    assert await RedisFeatureStore(client).load(many) == 2500
    assert len(await client.keys("aao:features:*")) == 2500


async def test_unreadable_value_is_unknown(caplog: pytest.LogCaptureFixture) -> None:
    client = FakeAsyncRedis()
    store = RedisFeatureStore(client)
    await client.set("aao:features:features-v1:subject:subj-1", '{"subject_id": "subj-1"}')
    with caplog.at_level(logging.WARNING, logger="orchestrator.features"):
        assert await store.subject("subj-1") is None
    assert "treated as unknown" in caplog.text


def test_ttl_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        RedisFeatureStore(FakeAsyncRedis(), ttl=timedelta(0))
