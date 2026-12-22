"""QA of step 5.2b (ADR-0052 §4, §7): baseline poisoning, erasure, leaks and slow stores.

Tests marked ``xfail(strict=True)`` document a bug found in QA (finding id in the reason);
they turn into failures the day the bug is fixed, so the marker must then be removed.
"""

import asyncio
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fakeredis import FakeAsyncRedis

from orchestrator.adapters.behavior_baseline_memory import InMemoryBehaviorBaselineStore
from orchestrator.adapters.behavior_baseline_redis import RedisBehaviorBaselineStore
from orchestrator.adapters.factor_simulators import DEMO_TRANSACTIONAL_PASSWORD
from orchestrator.domain.app_signals import AppSignals, TypedField
from orchestrator.domain.behavior_baseline import BaselineWrite, baseline_write
from orchestrator.domain.challenge import ChallengeError
from orchestrator.domain.enums import FactorType, Outcome
from orchestrator.ports.behavior_baseline import BehaviorBaselineStore
from tests.factories import FIXED_NOW
from tests.unit.application.test_rules_v4_shadow import (
    PASSWORD,
    SUBJECT,
    _baseline,
    _event,
    _runtime,
)
from tests.unit.domain.test_app_signals import signals, with_section

#: A cadence mean no other number in the payloads is likely to equal.
MARKER_MEAN = 4321


def _memory() -> BehaviorBaselineStore:
    return InMemoryBehaviorBaselineStore()


def _redis() -> BehaviorBaselineStore:
    return RedisBehaviorBaselineStore(FakeAsyncRedis())


# --- store level -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "make",
    [
        _memory,
        pytest.param(
            _redis,
            marks=pytest.mark.xfail(
                strict=True,
                reason="QA-M1: Redis erase() leaves held samples, a later pass restores them",
            ),
        ),
    ],
    ids=["memory", "redis"],
)
async def test_erase_also_forgets_held_samples(make: Any) -> None:
    """LGPD erasure: after erase(), a challenge that passes must not bring the customer back."""
    store = make()
    now = datetime.now(UTC)
    held = uuid4()
    await store.hold(held, "c1", PASSWORD, 210, now + timedelta(minutes=5))
    await store.erase("c1")
    released = await store.release(held, now + timedelta(minutes=1))
    assert await store.samples("c1", PASSWORD) == ()
    assert released is False


@pytest.mark.parametrize(
    "make",
    [
        _memory,
        pytest.param(
            _redis,
            marks=pytest.mark.xfail(
                strict=True,
                reason="QA-m2: Redis member is event_id|mean, so one event adds two samples",
            ),
        ),
    ],
    ids=["memory", "redis"],
)
async def test_one_event_is_one_sample_whatever_the_mean(make: Any) -> None:
    store = make()
    event = uuid4()
    await store.add("c1", PASSWORD, event, 200, FIXED_NOW)
    await store.add("c1", PASSWORD, event, 900, FIXED_NOW + timedelta(seconds=1))
    assert len(await store.samples("c1", PASSWORD)) == 1


@pytest.mark.parametrize("make", [_memory, _redis], ids=["memory", "redis"])
async def test_concurrent_releases_add_the_held_sample_once(make: Any) -> None:
    store = make()
    now = datetime.now(UTC)
    held = uuid4()
    await store.hold(held, "c1", PASSWORD, 210, now + timedelta(minutes=5))
    results = await asyncio.gather(*(store.release(held, now) for _ in range(5)))
    assert sorted(results) == [False, False, False, False, True]
    assert await store.samples("c1", PASSWORD) == (210,)


@pytest.mark.parametrize("make", [_memory, _redis], ids=["memory", "redis"])
async def test_the_baseline_never_keeps_more_than_n_and_k_is_five(make: Any) -> None:
    store = make()
    for i in range(25):
        await store.add("c1", PASSWORD, UUID(int=i + 1), 100 + i, FIXED_NOW + timedelta(seconds=i))
    assert await store.samples("c1", PASSWORD) == tuple(range(105, 125))


# --- what may feed the baseline (open question 6) --------------------------------------------


@pytest.mark.parametrize("outcome", list(Outcome))
def test_only_allow_adds_and_only_step_up_holds(outcome: Outcome) -> None:
    measured = AppSignals.model_validate(signals())
    expected = {Outcome.ALLOW: BaselineWrite.ADD, Outcome.STEP_UP: BaselineWrite.HOLD}
    assert baseline_write(measured, outcome) == expected.get(outcome)
    scenario = AppSignals.model_validate(signals(source="scenario", scenario="travel"))
    assert baseline_write(scenario, outcome) is None
    pasted = AppSignals.model_validate(with_section("typing", pasted=True))
    assert baseline_write(pasted, outcome) is None


async def _step_up(runtime: Any, event: Any) -> dict[str, Any]:
    response: dict[str, Any] = (await runtime.decisions.decide(event)).response
    assert response["outcome"] == "step_up"
    assert response["selected_factor"] == FactorType.TRANSACTIONAL_PASSWORD.value
    return response


async def _pass(runtime: Any, response: dict[str, Any]) -> dict[str, Any]:
    result = await runtime.challenges.verify(
        "bank-app",
        UUID(response["challenge_id"]),
        FactorType.TRANSACTIONAL_PASSWORD,
        DEMO_TRANSACTIONAL_PASSWORD,
        str(uuid4()),
    )
    view: dict[str, Any] = result.response
    return view


async def test_an_expired_challenge_never_feeds_the_baseline() -> None:
    runtime = _runtime()
    event = _event(with_section("typing", interval_mean_ms=230), subject_id="subj-demo-fraud-flag")
    response = await _step_up(runtime, event)
    later = FIXED_NOW + timedelta(minutes=10)
    runtime.challenges.clock = lambda: later
    with pytest.raises(ChallengeError) as refused:
        await _pass(runtime, response)
    assert refused.value.code == "CHALLENGE_CLOSED"  # expired: closed
    assert await _baseline(runtime).samples(event.subject_id, PASSWORD) == ()
    assert await _baseline(runtime).release(event.event_id, later) is False


@pytest.mark.xfail(
    strict=True,
    reason="QA-M2: the held sample is keyed by event_id; a second decision of the same event "
    "overwrites it, so the first challenge releases a sample whose challenge never passed",
)
async def test_a_second_decision_of_one_event_cannot_slip_its_sample_through() -> None:
    """Migration 0008: one event may be decided again with a new key, each with a challenge."""
    runtime = _runtime()
    subject = "subj-demo-fraud-flag"
    first = _event(with_section("typing", interval_mean_ms=230), subject_id=subject)
    second = _event(
        with_section("typing", interval_mean_ms=MARKER_MEAN),
        subject_id=subject,
        event_id=first.event_id,
    )
    r1 = await _step_up(runtime, first)
    r2 = await _step_up(runtime, second)
    assert r1["challenge_id"] != r2["challenge_id"]
    assert (await _pass(runtime, r1))["status"] == "passed"
    # Only the sample of the decision whose challenge passed may join; the second challenge
    # is still pending and may fail.
    assert await _baseline(runtime).samples(subject, PASSWORD) == (230,)


# --- no cadence mean anywhere but the baseline store (§7) ------------------------------------


async def test_the_cadence_mean_never_reaches_audit_idempotency_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    runtime = _runtime()
    subject = "subj-demo-fraud-flag"
    event = _event(with_section("typing", interval_mean_ms=MARKER_MEAN), subject_id=subject)
    response = await _step_up(runtime, event)
    assert (await _pass(runtime, response))["status"] == "passed"
    assert await _baseline(runtime).samples(subject, PASSWORD) == (MARKER_MEAN,)
    entries = await runtime.inspection.audit.for_event(event.event_id)
    assert {e.type for e in entries} >= {"decision"}
    dumped = json.dumps([e.payload for e in entries], default=str)
    assert str(MARKER_MEAN) not in dumped
    assert "interval_mean_ms" not in dumped
    replay = await runtime.decisions.decide(event)
    assert replay.replayed
    assert str(MARKER_MEAN) not in json.dumps(replay.response, default=str)
    assert str(MARKER_MEAN) not in caplog.text


class _Raising:
    """A store whose errors would carry the mean if anyone formatted the call's arguments."""

    async def samples(self, *args: Any) -> tuple[int, ...]:
        raise ConnectionError(f"redis down {args}")

    async def add(self, *args: Any) -> None:
        raise ConnectionError("redis down")

    async def hold(self, *args: Any) -> None:
        raise ConnectionError("redis down")

    async def release(self, *_: Any) -> bool:
        raise ConnectionError("redis down")

    async def erase(self, *_: Any) -> None:
        raise ConnectionError("redis down")


async def test_a_failing_store_logs_no_cadence_mean(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    runtime = _runtime()
    runtime.decisions.baseline = _Raising()
    event = _event(with_section("typing", interval_mean_ms=MARKER_MEAN))
    result = await runtime.decisions.decide(event)
    assert result.response["outcome"] == "allow"
    assert "could not feed the behavior baseline" in caplog.text
    assert str(MARKER_MEAN) not in caplog.text


# --- a slow store adds bounded latency, never a failure --------------------------------------


class _SlowWrites:
    def __init__(self) -> None:
        self.inner = InMemoryBehaviorBaselineStore()

    async def samples(self, subject_id: str, field: TypedField) -> tuple[int, ...]:
        return await self.inner.samples(subject_id, field)

    async def add(self, *_: Any) -> None:
        await asyncio.sleep(2)

    async def hold(self, *_: Any) -> None:
        await asyncio.sleep(2)

    async def release(self, *_: Any) -> bool:
        await asyncio.sleep(2)
        return True  # pragma: no cover - always timed out

    async def erase(self, *_: Any) -> None:
        return None


@pytest.mark.parametrize("subject", [SUBJECT, "subj-demo-fraud-flag"], ids=["allow", "step-up"])
async def test_a_slow_write_is_cut_at_the_timeout(subject: str) -> None:
    runtime, reference = _runtime(), _runtime()
    slow = _SlowWrites()
    runtime.decisions.baseline = slow
    runtime.challenges.baseline = slow
    event = _event(subject_id=subject)
    started = time.perf_counter()
    result = await runtime.decisions.decide(event)
    elapsed = time.perf_counter() - started
    expected = await reference.decisions.decide(event)
    assert {**result.response, "challenge_id": None} == {**expected.response, "challenge_id": None}
    assert elapsed < 1.0
    if result.response["outcome"] == "step_up":
        started = time.perf_counter()
        assert (await _pass(runtime, result.response))["status"] == "passed"
        assert time.perf_counter() - started < 1.0
