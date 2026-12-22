"""Cadence baseline stores (ADR-0052 §4): memory and Redis (fakeredis) behave the same."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fakeredis import FakeAsyncRedis

from orchestrator.adapters.behavior_baseline_memory import InMemoryBehaviorBaselineStore
from orchestrator.adapters.behavior_baseline_redis import (
    DEFAULT_PREFIX,
    RedisBehaviorBaselineStore,
)
from orchestrator.adapters.pix_volume_memory import InMemoryPixVolumeStore
from orchestrator.adapters.pix_volume_redis import RedisPixVolumeStore
from orchestrator.domain.app_signals import TypedField
from orchestrator.ports.behavior_baseline import BehaviorBaselineStore
from orchestrator.ports.pix_volume import PixVolumeStore
from tests.factories import FIXED_NOW

PASSWORD, AMOUNT = TypedField.PASSWORD, TypedField.PIX_AMOUNT

Factory = Callable[[int], BehaviorBaselineStore]


def _memory(size: int) -> BehaviorBaselineStore:
    return InMemoryBehaviorBaselineStore(size=size)


def _redis(size: int) -> BehaviorBaselineStore:
    return RedisBehaviorBaselineStore(FakeAsyncRedis(), size=size)


STORES = pytest.mark.parametrize("make", [_memory, _redis], ids=["memory", "redis"])


def _ids(n: int) -> list[UUID]:
    return [UUID(int=i + 1) for i in range(n)]


@STORES
async def test_keeps_the_last_n_oldest_first_per_customer_and_field(make: Factory) -> None:
    store = make(3)
    for i, event_id in enumerate(_ids(5)):
        await store.add("c1", PASSWORD, event_id, 100 + i, FIXED_NOW + timedelta(minutes=i))
    assert await store.samples("c1", PASSWORD) == (102, 103, 104)
    assert await store.samples("c1", AMOUNT) == ()
    assert await store.samples("c2", PASSWORD) == ()


@STORES
async def test_the_same_event_adds_nothing(make: Factory) -> None:
    store = make(20)
    event_id = uuid4()
    for _ in range(3):
        await store.add("c1", PASSWORD, event_id, 180, FIXED_NOW)
    assert await store.samples("c1", PASSWORD) == (180,)


@STORES
async def test_a_held_sample_joins_only_when_released_before_expiry(make: Factory) -> None:
    store = make(20)
    # Redis expires a held sample on its own clock (PXAT): hold relative to the real now.
    now = datetime.now(UTC)
    passed, expired, never = uuid4(), uuid4(), uuid4()
    until = now + timedelta(minutes=5)
    await store.hold(passed, "c1", PASSWORD, 210, until)
    assert await store.samples("c1", PASSWORD) == ()
    assert await store.release(passed, now + timedelta(minutes=1)) is True
    assert await store.samples("c1", PASSWORD) == (210,)
    # Released once: a second release (a replayed verification) adds nothing.
    assert await store.release(passed, now + timedelta(minutes=2)) is False
    assert await store.release(never, now) is False
    # Released after its challenge's expiry (clock skew): refused by both adapters.
    await store.hold(expired, "c1", PASSWORD, 999, until)
    assert await store.release(expired, until + timedelta(seconds=1)) is False
    assert await store.samples("c1", PASSWORD) == (210,)


@STORES
async def test_erase_deletes_every_field_of_the_customer(make: Factory) -> None:
    store = make(20)
    await store.add("c1", PASSWORD, uuid4(), 100, FIXED_NOW)
    await store.add("c1", AMOUNT, uuid4(), 300, FIXED_NOW)
    await store.add("c2", PASSWORD, uuid4(), 150, FIXED_NOW)
    held = uuid4()
    await store.hold(held, "c1", PASSWORD, 120, FIXED_NOW + timedelta(minutes=5))
    await store.erase("c1")
    assert await store.samples("c1", PASSWORD) == ()
    assert await store.samples("c1", AMOUNT) == ()
    assert await store.samples("c2", PASSWORD) == (150,)
    assert await store.release(held, FIXED_NOW) is False


async def test_redis_layout_ttl_and_held_expiry() -> None:
    client = FakeAsyncRedis()
    store = RedisBehaviorBaselineStore(client)
    event_id = uuid4()
    await store.add("bank-cust-1", PASSWORD, event_id, 180, FIXED_NOW)
    key = f"{DEFAULT_PREFIX}:bank-cust-1:password"
    assert DEFAULT_PREFIX == "aao:baseline:cadence-v2"
    assert await client.zrange(key, 0, -1) == [str(event_id).encode()]
    assert await client.hgetall(f"{key}:means") == {str(event_id).encode(): b"180"}
    for k in (key, f"{key}:means"):
        assert 89 * 86400 < await client.ttl(k) <= 90 * 86400
    # A hold already past its challenge's expiry is gone at once.
    held = uuid4()
    await store.hold(held, "bank-cust-1", PASSWORD, 200, FIXED_NOW - timedelta(minutes=1))
    assert await store.release(held, FIXED_NOW) is False


async def test_redis_held_index_expires_with_the_latest_hold() -> None:
    client = FakeAsyncRedis()
    store = RedisBehaviorBaselineStore(client)
    now = datetime.now(UTC)
    first, second = uuid4(), uuid4()
    await store.hold(second, "c1", PASSWORD, 200, now + timedelta(minutes=10))
    await store.hold(first, "c1", PASSWORD, 210, now + timedelta(minutes=5))
    index = f"{DEFAULT_PREFIX}:held-index:c1"
    assert 9 * 60_000 < await client.pttl(index) <= 10 * 60_000
    assert await store.release(first, now) is True
    assert await client.smembers(index) == {str(second).encode()}


async def test_a_held_sample_keeps_its_event_so_the_event_counts_once() -> None:
    for store in (InMemoryBehaviorBaselineStore(), RedisBehaviorBaselineStore(FakeAsyncRedis())):
        now = datetime.now(UTC)
        event_id, challenge = uuid4(), uuid4()
        await store.add("c1", PASSWORD, event_id, 200, now)
        await store.hold(
            challenge, "c1", PASSWORD, 900, now + timedelta(minutes=5), event_id=event_id
        )
        assert await store.release(challenge, now) is True
        assert await store.samples("c1", PASSWORD) == (200,)


async def test_memory_baseline_expires_when_idle() -> None:
    now = [FIXED_NOW]
    store = InMemoryBehaviorBaselineStore(idle_ttl=timedelta(days=90), clock=lambda: now[0])
    await store.add("c1", PASSWORD, uuid4(), 100, FIXED_NOW)
    now[0] = FIXED_NOW + timedelta(days=89)
    assert await store.samples("c1", PASSWORD) == (100,)
    now[0] = FIXED_NOW + timedelta(days=91)
    assert await store.samples("c1", PASSWORD) == ()
    # Writes after an idle gap start a new baseline.
    late = InMemoryBehaviorBaselineStore(idle_ttl=timedelta(days=90))
    await late.add("c1", PASSWORD, uuid4(), 100, FIXED_NOW)
    await late.add("c1", PASSWORD, uuid4(), 200, FIXED_NOW + timedelta(days=91))
    assert await late.samples("c1", PASSWORD) == (200,)


@pytest.mark.parametrize("cls", [InMemoryBehaviorBaselineStore, RedisBehaviorBaselineStore])
def test_size_and_ttl_must_be_positive(cls: type) -> None:
    args = (FakeAsyncRedis(),) if cls is RedisBehaviorBaselineStore else ()
    with pytest.raises(ValueError, match="positive"):
        cls(*args, size=0)
    with pytest.raises(ValueError, match="positive"):
        cls(*args, idle_ttl=timedelta(0))


@pytest.mark.parametrize(
    "store",
    [InMemoryPixVolumeStore(), RedisPixVolumeStore(FakeAsyncRedis())],
    ids=["memory", "redis"],
)
async def test_pix_count_in_a_window(store: PixVolumeStore) -> None:
    for minutes in (90, 50, 10, 10):
        event_id = uuid4() if minutes != 10 else UUID(int=10)  # the same Pix twice
        await store.add("s", event_id, Decimal("10.00"), FIXED_NOW - timedelta(minutes=minutes))
    hour = FIXED_NOW - timedelta(hours=1)
    assert await store.count("s", hour, FIXED_NOW) == 2
    assert await store.count("s", hour - timedelta(hours=1), FIXED_NOW) == 3
    assert await store.count("other", hour, FIXED_NOW) == 0
