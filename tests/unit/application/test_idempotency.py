import asyncio
from datetime import timedelta

import pytest
from pydantic import JsonValue

from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.application.idempotency import run_idempotent
from orchestrator.domain.idempotency import (
    IdempotencyConflictError,
    IdempotencyErrorCode,
    request_fingerprint,
)
from orchestrator.ports.idempotency import IdempotencyStore
from tests.factories import FIXED_NOW


class _Counter:
    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self) -> dict[str, JsonValue]:
        self.calls += 1
        return {"call": self.calls}


def test_fingerprint_ignores_key_order() -> None:
    assert request_fingerprint({"a": 1, "b": [1, 2]}) == request_fingerprint({"b": [1, 2], "a": 1})
    assert request_fingerprint({"a": 1}) != request_fingerprint({"a": 2})


async def test_same_request_is_replayed_not_reprocessed() -> None:
    store: IdempotencyStore = InMemoryIdempotencyStore()
    op = _Counter()
    first = await run_idempotent(store, scope="c1", key="k", request={"x": 1}, operation=op)
    second = await run_idempotent(store, scope="c1", key="k", request={"x": 1}, operation=op)
    assert (first.replayed, second.replayed) == (False, True)
    assert first.response == second.response == {"call": 1}
    assert op.calls == 1


async def test_same_key_different_request_conflicts() -> None:
    store = InMemoryIdempotencyStore()
    op = _Counter()
    await run_idempotent(store, scope="c1", key="k", request={"x": 1}, operation=op)
    with pytest.raises(IdempotencyConflictError) as exc:
        await run_idempotent(store, scope="c1", key="k", request={"x": 2}, operation=op)
    assert exc.value.code is IdempotencyErrorCode.KEY_REUSED_WITH_DIFFERENT_REQUEST


async def test_keys_are_scoped_per_consumer() -> None:
    store = InMemoryIdempotencyStore()
    op = _Counter()
    await run_idempotent(store, scope="c1", key="k", request={"x": 1}, operation=op)
    other = await run_idempotent(store, scope="c2", key="k", request={"x": 2}, operation=op)
    assert not other.replayed
    assert op.calls == 2


async def test_concurrent_duplicate_is_rejected_while_in_progress() -> None:
    store = InMemoryIdempotencyStore()
    gate = asyncio.Event()

    async def slow() -> dict[str, JsonValue]:
        await gate.wait()
        return {"ok": True}

    first = asyncio.create_task(
        run_idempotent(store, scope="c1", key="k", request={}, operation=slow)
    )
    await asyncio.sleep(0)
    with pytest.raises(IdempotencyConflictError) as exc:
        await run_idempotent(store, scope="c1", key="k", request={}, operation=slow)
    assert exc.value.code is IdempotencyErrorCode.REQUEST_IN_PROGRESS
    gate.set()
    assert (await first).response == {"ok": True}


async def test_failed_operation_releases_key_for_retry() -> None:
    store = InMemoryIdempotencyStore()

    async def boom() -> dict[str, JsonValue]:
        raise RuntimeError("provider exploded")

    with pytest.raises(RuntimeError):
        await run_idempotent(store, scope="c1", key="k", request={}, operation=boom)
    retry = await run_idempotent(store, scope="c1", key="k", request={}, operation=_Counter())
    assert not retry.replayed


async def test_expired_key_can_be_reused() -> None:
    now = [FIXED_NOW]
    store = InMemoryIdempotencyStore(ttl=timedelta(minutes=5), clock=lambda: now[0])
    op = _Counter()
    await run_idempotent(store, scope="c1", key="k", request={"x": 1}, operation=op)
    now[0] = FIXED_NOW + timedelta(minutes=5)
    result = await run_idempotent(store, scope="c1", key="k", request={"x": 2}, operation=op)
    assert not result.replayed
    assert op.calls == 2


async def test_release_keeps_completed_responses() -> None:
    store = InMemoryIdempotencyStore()
    await run_idempotent(store, scope="c1", key="k", request={}, operation=_Counter())
    await store.release("c1", "k")
    await store.release("c1", "missing")
    assert await store.reserve("c1", "k", request_fingerprint({})) == {"call": 1}


async def test_complete_without_reservation_fails() -> None:
    with pytest.raises(LookupError):
        await InMemoryIdempotencyStore().complete("c1", "k", {})


def test_ttl_must_be_positive() -> None:
    with pytest.raises(ValueError, match="ttl"):
        InMemoryIdempotencyStore(ttl=timedelta(0))
