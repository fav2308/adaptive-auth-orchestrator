from datetime import timedelta

import pytest
from fakeredis import FakeAsyncRedis
from pydantic import JsonValue

from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.application.idempotency import run_idempotent
from orchestrator.domain.idempotency import (
    IdempotencyConflictError,
    IdempotencyErrorCode,
    request_fingerprint,
)
from orchestrator.ports.idempotency import IdempotencyStore


@pytest.fixture
def store() -> RedisIdempotencyStore:
    return RedisIdempotencyStore(FakeAsyncRedis(), ttl=timedelta(minutes=5))


async def _op() -> dict[str, JsonValue]:
    return {"outcome": "allow", "n": 1}


async def test_replays_completed_response(store: IdempotencyStore) -> None:
    first = await run_idempotent(store, scope="c1", key="k", request={"a": 1}, operation=_op)
    second = await run_idempotent(store, scope="c1", key="k", request={"a": 1}, operation=_op)
    assert (first.replayed, second.replayed) == (False, True)
    assert second.response == {"outcome": "allow", "n": 1}


async def test_conflicting_request_and_in_progress(store: RedisIdempotencyStore) -> None:
    fp = request_fingerprint({"a": 1})
    assert await store.reserve("c1", "k", fp) is None
    with pytest.raises(IdempotencyConflictError) as in_progress:
        await store.reserve("c1", "k", fp)
    assert in_progress.value.code is IdempotencyErrorCode.REQUEST_IN_PROGRESS
    with pytest.raises(IdempotencyConflictError) as reused:
        await store.reserve("c1", "k", request_fingerprint({"a": 2}))
    assert reused.value.code is IdempotencyErrorCode.KEY_REUSED_WITH_DIFFERENT_REQUEST


async def test_scope_isolation_and_release(store: RedisIdempotencyStore) -> None:
    fp = request_fingerprint({})
    assert await store.reserve("c1", "k", fp) is None
    assert await store.reserve("c2", "k", fp) is None
    await store.release("c1", "k")
    assert await store.reserve("c1", "k", fp) is None


async def test_release_does_not_drop_completed(store: RedisIdempotencyStore) -> None:
    fp = request_fingerprint({})
    await store.reserve("c1", "k", fp)
    await store.complete("c1", "k", {"ok": True})
    await store.release("c1", "k")
    assert await store.reserve("c1", "k", fp) == {"ok": True}


async def test_keys_expire() -> None:
    client = FakeAsyncRedis()
    store = RedisIdempotencyStore(client, ttl=timedelta(seconds=30), prefix="t")
    await store.reserve("c1", "k", "fp")
    ttl_ms = await client.pttl("t:c1:k")
    assert 0 < ttl_ms <= 30_000


async def test_complete_without_reservation_fails(store: RedisIdempotencyStore) -> None:
    with pytest.raises(LookupError):
        await store.complete("c1", "missing", {})


def test_ttl_must_be_positive() -> None:
    with pytest.raises(ValueError, match="ttl"):
        RedisIdempotencyStore(FakeAsyncRedis(), ttl=timedelta(0))
