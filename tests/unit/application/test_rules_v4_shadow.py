"""Scorer v4 in shadow with the cadence baseline (ADR-0052 §4), end to end in memory.

The active decision never changes; the shadow section keeps results only; the baseline is fed
by allowed events and passed challenges only, never by a deny, a review or a scenario event.
"""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from orchestrator.adapters.behavior_baseline_memory import InMemoryBehaviorBaselineStore
from orchestrator.adapters.factor_simulators import DEMO_TRANSACTIONAL_PASSWORD
from orchestrator.adapters.pix_volume_memory import InMemoryPixVolumeStore
from orchestrator.application.backtest import SCORERS
from orchestrator.application.load_check import run_load_check, synthetic_events
from orchestrator.bootstrap import Runtime, build_runtime, resolve_timeouts
from orchestrator.config import Settings
from orchestrator.domain.app_context import map_context
from orchestrator.domain.app_signals import (
    AppSignals,
    InvalidAppSignalsError,
    TypedField,
    marker_scenario,
    marker_source,
)
from orchestrator.domain.enums import FactorType, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.explanation import DecisionFacts
from orchestrator.domain.scoring_v2 import FeatureView
from orchestrator.domain.sla import budget_stages
from tests.factories import FIXED_NOW, make_context, make_event
from tests.unit.domain.test_app_signals import signals, with_section
from tests.unit.domain.test_habitual_context import _signals

PASSWORD = TypedField.PASSWORD
SUBJECT = "subj-synthetic-0001"
STEADY = (180, 190, 200, 210, 220)


def _runtime(**settings: Any) -> Runtime:
    base: dict[str, Any] = {
        "sim_device_latency_ms": 0,
        "sim_bureau_latency_ms": 0,
        "shadow_scoring": True,
        "demo_scenarios": True,
    }
    base.update(settings)
    runtime = build_runtime(Settings(**base))
    runtime.decisions.clock = lambda: FIXED_NOW
    runtime.challenges.clock = lambda: FIXED_NOW
    return runtime


def _baseline(runtime: Runtime) -> InMemoryBehaviorBaselineStore:
    store = runtime.decisions.baseline
    assert isinstance(store, InMemoryBehaviorBaselineStore)
    return store


def _event(raw: dict[str, Any] | None = None, **overrides: Any) -> AuthEvent:
    """A bank-app event with fresh ids; ``raw=None`` keeps the default signals."""
    use_case = overrides.pop("use_case", UseCase.LOGIN)
    mapped = map_context(AppSignals.model_validate(raw or signals()), None, None)
    data: dict[str, Any] = {
        "event_id": uuid4(),
        "idempotency_key": str(uuid4()),
        "context": make_context(
            consumer_id="bank-app",
            cost_center="CC-5500",
            business_unit="digital-bank",
            use_case=use_case,
        ),
        "subject_id": SUBJECT,
        "location": mapped.location,
        "network_id": mapped.network_id,
        "app_signals": mapped.app_signals,
    }
    data.update(overrides)
    return make_event(use_case=use_case, **data)


async def _decision(runtime: Runtime, event: AuthEvent) -> dict[str, Any]:
    entries = await runtime.inspection.audit.for_event(event.event_id)
    payload: dict[str, Any] = next(e.payload for e in entries if e.type == "decision")
    return payload


async def _seed(runtime: Runtime, samples: tuple[int, ...] = STEADY) -> None:
    store = _baseline(runtime)
    for i, mean in enumerate(samples):
        await store.add(SUBJECT, PASSWORD, UUID(int=i + 1), mean, FIXED_NOW - timedelta(days=1))


# --- the active decision never changes ------------------------------------------------------


async def test_active_decisions_are_identical_with_and_without_app_signals() -> None:
    """Every risky app signal at once, a baseline it breaks, shadow on: same active result."""
    risky = {
        **with_section("typing", interval_mean_ms=900, pasted=True),
        "device": {
            "platform": "android",
            "os_major": 14,
            "physical": False,
            "rooted": True,
            "app_version": "1.0.0",
        },
    }
    for use_case, value in ((UseCase.LOGIN, None), (UseCase.PIX, Decimal("200.00"))):
        with_app, without = _runtime(), _runtime()
        await _seed(with_app)
        event = _event(risky, use_case=use_case, value_brl=value)
        plain = event.model_copy(update={"app_signals": None})
        a = await with_app.decisions.decide(event)
        b = await without.decisions.decide(plain)
        # Challenge ids are random per runtime; everything else is the same.
        assert {**a.response, "challenge_id": None} == {**b.response, "challenge_id": None}
        pa, pb = await _decision(with_app, event), await _decision(without, plain)
        for section in ("assessment", "policy_result", "decision", "factor_choice", "shadow"):
            assert pa[section] == pb[section], section
        costs_a = await with_app.inspection.costs.for_event(event.event_id)
        costs_b = await without.inspection.costs.for_event(event.event_id)
        assert [(c.item, c.cost_brl) for c in costs_a] == [(c.item, c.cost_brl) for c in costs_b]
        # Only the shadow scorer saw the app signals.
        assert pa["shadow_score"]["score"] > pb["shadow_score"]["score"]
        assert "APP_DEVICE_EMULATOR" in pa["shadow_score"]["reason_codes"]


# --- the shadow section ---------------------------------------------------------------------


async def test_the_shadow_section_keeps_results_never_the_means() -> None:
    runtime = _runtime()
    await _seed(runtime)
    event = _event(with_section("typing", interval_mean_ms=4321, interval_stdev_ms=1234))
    await runtime.decisions.decide(event)
    payload = await _decision(runtime, event)
    v4 = payload["shadow_score"]
    assert v4["scorer_version"] == "rules-v4"
    app = v4["app_rules"]
    assert app["weights"] == "provisional"
    assert app["baseline_count"] == 5
    assert app["sample_size"] == 8
    assert app["cadence_z"] == round((4321 - 200) / 20, 1)
    assert app["reason_codes"] == ["TYPING_CADENCE_ANOMALY"]
    assert "TYPING_CADENCE_ANOMALY" in v4["reason_codes"]
    text = json.dumps(payload)
    assert "interval_mean_ms" not in text
    assert "interval_stdev_ms" not in text
    shadow = json.dumps(v4)
    assert "4321" not in shadow
    assert "1234" not in shadow


async def test_first_logins_have_no_baseline() -> None:
    runtime = _runtime()
    event = _event()
    await runtime.decisions.decide(event)
    app = (await _decision(runtime, event))["shadow_score"]["app_rules"]
    assert (app["baseline_count"], app["cadence_z"]) == (0, None)
    assert app["reason_codes"] == ["BEHAVIOR_NO_BASELINE"]


class _Broken:
    async def samples(self, *_: Any) -> tuple[int, ...]:
        raise ConnectionError("redis down")

    async def add(self, *_: Any) -> None:
        raise ConnectionError("redis down")

    async def hold(self, *_: Any) -> None:
        raise ConnectionError("redis down")

    async def release(self, *_: Any) -> bool:
        raise ConnectionError("redis down")

    async def erase(self, *_: Any) -> None:  # pragma: no cover - not used by decisions
        raise ConnectionError("redis down")


class _Slow(_Broken):
    async def samples(self, *_: Any) -> tuple[int, ...]:
        await asyncio.sleep(1)
        return STEADY  # pragma: no cover - always timed out


@pytest.mark.parametrize("store", [_Broken(), _Slow(), None], ids=["down", "slow", "none"])
async def test_a_baseline_that_does_not_answer_is_unavailable_and_the_decision_stands(
    store: Any,
) -> None:
    runtime, reference = _runtime(), _runtime()
    runtime.decisions.baseline = store
    event = _event()
    result = await runtime.decisions.decide(event)
    expected = await reference.decisions.decide(event)
    assert result.response == expected.response
    app = (await _decision(runtime, event))["shadow_score"]["app_rules"]
    assert app["baseline_available"] is False
    assert app["reason_codes"] == ["BEHAVIOR_BASELINE_UNAVAILABLE"]


async def test_pix_velocity_reads_the_live_pix_counter() -> None:
    runtime = _runtime()
    volume = runtime.decisions.pix_volume
    assert isinstance(volume, InMemoryPixVolumeStore)
    for minutes in (5, 20, 40):
        at = FIXED_NOW - timedelta(minutes=minutes)
        await volume.add(SUBJECT, uuid4(), Decimal("10.00"), at)
    event = _event(signals(typing=None), use_case=UseCase.PIX, value_brl=Decimal("50.00"))
    await runtime.decisions.decide(event)
    app = (await _decision(runtime, event))["shadow_score"]["app_rules"]
    assert app["pix_count_1h"] == 3
    assert app["reason_codes"] == ["PIX_VELOCITY_1H"]


async def test_a_counter_that_does_not_answer_counts_nothing() -> None:
    runtime = _runtime()

    class _Down(InMemoryPixVolumeStore):
        async def count(self, *_: Any) -> int:
            raise ConnectionError("redis down")

    runtime.decisions.pix_volume = _Down()
    event = _event(signals(typing=None), use_case=UseCase.PIX, value_brl=Decimal("50.00"))
    await runtime.decisions.decide(event)
    app = (await _decision(runtime, event))["shadow_score"]["app_rules"]
    assert app["pix_count_1h"] is None


async def test_without_a_pix_counter_there_is_no_count() -> None:
    runtime = _runtime()
    runtime.decisions.pix_volume = None
    event = _event(signals(typing=None), use_case=UseCase.PIX, value_brl=Decimal("50.00"))
    await runtime.decisions.decide(event)
    assert (await _decision(runtime, event))["shadow_score"]["app_rules"]["pix_count_1h"] is None


async def test_app_reads_are_cancelled_when_enrichment_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Watched(_Broken):
        cancelled = False

        async def samples(self, *_: Any) -> tuple[int, ...]:
            try:
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                _Watched.cancelled = True
                raise
            return STEADY  # pragma: no cover - always cancelled

    runtime = _runtime()
    runtime.decisions.baseline = _Watched()
    runtime.decisions.baseline_timeout_ms = 5_000

    async def boom(*_: Any) -> Any:
        await asyncio.sleep(0.01)  # the app reads are under way
        raise RuntimeError("enrichment broke")

    monkeypatch.setattr(runtime.decisions.enricher, "enrich", boom)
    with pytest.raises(RuntimeError, match="enrichment broke"):
        await runtime.decisions.decide(_event())
    await asyncio.sleep(0.01)
    assert _Watched.cancelled


async def test_without_shadow_scoring_nothing_is_read_or_kept() -> None:
    runtime = _runtime(shadow_scoring=False)
    assert runtime.decisions.baseline is None
    assert runtime.challenges.baseline is None
    event = _event()
    await runtime.decisions.decide(event)
    assert (await _decision(runtime, event))["shadow_score"] is None


# --- what feeds the baseline ----------------------------------------------------------------


async def test_an_allow_feeds_the_baseline_and_a_replay_adds_nothing() -> None:
    runtime = _runtime()
    event = _event(with_section("typing", interval_mean_ms=190))
    first = await runtime.decisions.decide(event)
    assert first.response["outcome"] == "allow"
    replay = await runtime.decisions.decide(event)
    assert replay.replayed
    assert await _baseline(runtime).samples(SUBJECT, PASSWORD) == (190,)


@pytest.mark.parametrize(
    ("raw", "overrides"),
    [
        (signals(source="scenario", scenario="travel"), {}),
        (with_section("typing", pasted=True), {}),
        (signals(typing=None), {}),
        (signals(), {"subject_id": "subj-demo-kyc-rejected"}),  # deny
    ],
    ids=["scenario", "pasted", "no-typing", "deny"],
)
async def test_these_never_feed_the_baseline(
    raw: dict[str, Any], overrides: dict[str, Any]
) -> None:
    runtime = _runtime()
    event = _event(raw, **overrides)
    await runtime.decisions.decide(event)
    store = _baseline(runtime)
    assert await store.samples(event.subject_id, PASSWORD) == ()
    assert await store.release(event.event_id, FIXED_NOW) is False


async def test_a_failed_write_never_fails_the_decision() -> None:
    runtime = _runtime()
    runtime.decisions.baseline = _Broken()
    result = await runtime.decisions.decide(_event())
    assert result.response["outcome"] == "allow"


async def _step_up(runtime: Runtime) -> tuple[AuthEvent, dict[str, Any]]:
    event = _event(with_section("typing", interval_mean_ms=230), subject_id="subj-demo-fraud-flag")
    response = (await runtime.decisions.decide(event)).response
    assert response["outcome"] == "step_up"
    assert response["selected_factor"] == FactorType.TRANSACTIONAL_PASSWORD.value
    return event, response


async def _verify(runtime: Runtime, response: dict[str, Any], answer: str) -> dict[str, Any]:
    result = await runtime.challenges.verify(
        "bank-app",
        UUID(response["challenge_id"]),
        FactorType.TRANSACTIONAL_PASSWORD,
        answer,
        str(uuid4()),
    )
    view: dict[str, Any] = result.response
    return view


async def test_a_step_up_feeds_the_baseline_only_when_its_challenge_passes() -> None:
    runtime = _runtime()
    store = _baseline(runtime)
    event, response = await _step_up(runtime)
    assert await store.samples(event.subject_id, PASSWORD) == ()
    wrong = await _verify(runtime, response, "0000")
    assert wrong["status"] == "pending"
    assert await store.samples(event.subject_id, PASSWORD) == ()
    passed = await _verify(runtime, response, DEMO_TRANSACTIONAL_PASSWORD)
    assert passed["status"] == "passed"
    assert await store.samples(event.subject_id, PASSWORD) == (230,)


async def test_a_failed_challenge_never_feeds_the_baseline() -> None:
    runtime = _runtime()
    event, response = await _step_up(runtime)
    view: dict[str, Any] = {}
    for _ in range(5):
        view = await _verify(runtime, response, "0000")
        if view["status"] != "pending":
            break
    assert view["status"] == "failed"
    assert await _baseline(runtime).samples(event.subject_id, PASSWORD) == ()


async def test_a_release_that_fails_never_fails_the_verification() -> None:
    runtime = _runtime()
    _, response = await _step_up(runtime)
    runtime.challenges.baseline = _Broken()
    passed = await _verify(runtime, response, DEMO_TRANSACTIONAL_PASSWORD)
    assert passed["status"] == "passed"


# --- the demo guard on decisions (QA finding M1) --------------------------------------------


@pytest.mark.parametrize(
    ("settings", "consumer"),
    [
        ({"demo_scenarios": False}, "bank-app"),
        ({"environment": "production"}, "bank-app"),
        ({}, "cards-app"),
    ],
    ids=["scenarios-off", "production", "not-demo-consumer"],
)
async def test_a_scenario_event_needs_every_guard(settings: dict[str, Any], consumer: str) -> None:
    if settings.get("environment") == "production":
        # The process refuses to start like this; check the service guard on its own.
        runtime = _runtime()
        runtime.decisions.environment = "production"
    else:
        runtime = _runtime(**settings)
    event = _event(signals(source="scenario", scenario="travel"))
    if consumer != "bank-app":
        event = event.model_copy(update={"context": make_context()})
    with pytest.raises(InvalidAppSignalsError):
        await runtime.decisions.decide(event)
    assert not await runtime.inspection.audit.for_event(event.event_id)


def test_demo_scenarios_refuse_to_start_in_production() -> None:
    with pytest.raises(ValueError, match="production"):
        build_runtime(Settings(environment="production", demo_scenarios=True))


def test_the_budget_counts_the_baseline_read_alongside_enrichment() -> None:
    timeouts = resolve_timeouts(Settings())
    stages = budget_stages(
        timeouts, feature_ms=0, pix_volume_ms=20, shadow_ms=50, reserve_ms=10, baseline_ms=9_999
    )
    assert stages["enrichment"] == 9_999


# --- LLM facts and backtest -------------------------------------------------------------------


async def test_llm_facts_carry_the_scenario_flag_and_never_the_signals() -> None:
    runtime = _runtime()
    scenario = _event(signals(source="scenario", scenario="travel"))
    device = _event()
    for event in (scenario, device):
        await runtime.decisions.decide(event)
    facts = {}
    for event in (scenario, device):
        (entry,) = [
            e
            for e in await runtime.inspection.audit.for_event(event.event_id)
            if e.type == "decision"
        ]
        facts[event.event_id] = DecisionFacts.from_audit(
            entry.audit_id, entry.timestamp, entry.payload
        )
    assert facts[scenario.event_id].app_scenario == "travel"
    assert facts[device.event_id].app_scenario is None
    dumped = json.dumps(facts[scenario.event_id].model_dump(mode="json"))
    for leaked in ("typing", "wifi_hash", "geohash", "app_signals", "cadence"):
        assert leaked not in dumped


def test_facts_without_a_marker_have_no_scenario() -> None:
    assert marker_scenario(None) is None
    assert marker_scenario({"source": "device", "scenario": None}) is None
    assert marker_scenario({"source": "scenario", "scenario": 3}) is None
    assert marker_scenario({"source": "scenario", "scenario": ""}) is None
    assert marker_scenario({"source": "scenario", "scenario": "travel"}) == "travel"
    assert marker_source({"source": "phone"}) is None
    assert marker_source({"source": 1}) is None
    assert marker_source("device") is None


def test_the_backtest_knows_rules_v4() -> None:
    scorer = SCORERS["rules-v4"]
    assert scorer.uses_features
    event = make_event()
    view = FeatureView.unavailable()
    sigs = _signals()
    assert scorer.run(event, sigs, view).score == SCORERS["rules-v3"].run(event, sigs, view).score
    assert scorer.run(event, sigs, view).scorer_version == "rules-v4"


async def test_p95_stays_in_budget_with_the_baseline_read_on() -> None:
    """ADR-0052 §8: the load check with scorer v4, app signals and a baseline to read."""
    runtime = build_runtime(Settings(sim_latency_profile="sla", shadow_scoring=True))
    now = datetime.now(UTC)
    app = AppSignals.model_validate(signals(collected_at=now.isoformat(), geo=None, network=None))
    events = [e.model_copy(update={"app_signals": app}) for e in synthetic_events(60, at=now)]
    store = runtime.decisions.baseline
    assert store is not None
    for event in events:
        for i, mean in enumerate(STEADY):
            await store.add(event.subject_id, PASSWORD, UUID(int=i + 1), mean, now)
    result = await run_load_check(runtime.decisions, events, concurrency=20, budget_ms=300)
    assert result.passed
    assert result.errors == 0


async def test_the_write_runs_after_the_answer_and_settle_waits_for_it() -> None:
    """QA m3: the sample is written off the answer's path, so the budget is unchanged."""
    runtime = _runtime()
    store = _baseline(runtime)
    gate = asyncio.Event()

    class _Gated(InMemoryBehaviorBaselineStore):
        async def add(self, *args: Any) -> None:
            await gate.wait()
            await store.add(*args)

    runtime.decisions.baseline = _Gated()
    runtime.decisions.baseline_timeout_ms = 5_000
    event = _event(with_section("typing", interval_mean_ms=190))
    assert (await runtime.decisions.decide(event)).response["outcome"] == "allow"
    assert await store.samples(SUBJECT, PASSWORD) == ()
    gate.set()
    await runtime.decisions.settle()
    assert await store.samples(SUBJECT, PASSWORD) == (190,)
    await runtime.decisions.settle()  # nothing in flight
