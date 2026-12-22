"""Scorer v4: the app-signal rules (ADR-0052 §4) and the cadence baseline maths. Pure."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from orchestrator.domain.app_context import map_context
from orchestrator.domain.app_rules import (
    APP_REASON_CODES,
    APP_RULES_V1,
    AppResult,
    AppView,
    app_points,
)
from orchestrator.domain.app_signals import AppSignals
from orchestrator.domain.behavior_baseline import (
    BASELINE_IDLE_TTL,
    BASELINE_MIN_SAMPLES,
    BASELINE_SIZE,
    BaselineWrite,
    CadenceView,
    baseline_write,
    cadence_z,
    rounded_z,
)
from orchestrator.domain.enums import Outcome, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.features import DeviceUse
from orchestrator.domain.policy import SECURITY_FLOORS
from orchestrator.domain.scoring_v2 import (
    HABITUAL_CONTEXT,
    RULES_V3,
    RULES_V4,
    FeatureView,
    score_v2,
    score_with_app,
)
from tests.factories import make_event
from tests.unit.domain.test_app_signals import WIFI_HASH, signals, with_section
from tests.unit.domain.test_features import AS_OF, device, subject
from tests.unit.domain.test_habitual_context import DEVICE, HOME, _signals

RULES = APP_RULES_V1
#: A steady customer: means around 200 ms, sample stdev about 15.8 (floored at 20).
STEADY = (180, 190, 200, 210, 220)
WIFI = f"wifi:{WIFI_HASH}"


def _event(raw: dict[str, Any] | None = None, **overrides: Any) -> AuthEvent:
    """A login from the bank app at a habitual place, with these app signals."""
    mapped = map_context(AppSignals.model_validate(raw or signals()), None, None)
    data: dict[str, Any] = {
        "timestamp": AS_OF,
        "device_id": DEVICE,
        "location": mapped.location,
        "network_id": mapped.network_id,
        "app_signals": mapped.app_signals,
    }
    data.update(overrides)
    return make_event(**data)


def _habitual(**subject_kw: Any) -> FeatureView:
    """Device bound 60 days, the app's Wi-Fi known, the geohash cell a habitual place."""
    data: dict[str, Any] = {
        "devices_first_seen": (
            DeviceUse(device_id=DEVICE, first_seen_at=AS_OF - timedelta(days=60)),
        ),
        "networks_90d": (WIFI,),
        "places_90d": (HOME,),
    }
    data.update(subject_kw)
    return FeatureView(available=True, subject=subject(**data), device=device())


def _run(event: AuthEvent, view: AppView, features: FeatureView | None = None) -> AppResult:
    known = features or _habitual()
    return app_points(event, known.subject, view, RULES)


def _codes(event: AuthEvent, view: AppView, features: FeatureView | None = None) -> list[str]:
    return [code for code, _ in _run(event, view, features).fired]


def _typing(mean: int, **kw: Any) -> dict[str, Any]:
    return with_section("typing", interval_mean_ms=mean, **kw)


BASELINE = AppView(CadenceView(True, STEADY))


# --- baseline maths -------------------------------------------------------------------------


def test_baseline_constants_are_the_pm_answers() -> None:
    assert (BASELINE_SIZE, BASELINE_MIN_SAMPLES) == (20, 5)
    assert timedelta(days=90) == BASELINE_IDLE_TTL
    assert RULES.baseline_min_samples == BASELINE_MIN_SAMPLES
    assert RULES.cadence_z_from == 3.0


def test_cadence_z_uses_the_sample_stdev_with_a_floor() -> None:
    assert cadence_z(200, STEADY, 1) == 0
    # stdev of STEADY is 15.81: (250 - 200) / 15.81 = 3.16
    assert rounded_z(cadence_z(250, STEADY, 1)) == 3.2
    # Floored at 20 ms: (250 - 200) / 20 = 2.5
    assert cadence_z(250, STEADY, 20) == 2.5
    # A perfectly regular baseline: the floor keeps the division defined.
    assert cadence_z(230, (200,) * 5, 20) == 1.5
    with pytest.raises(ValueError, match="two samples"):
        cadence_z(200, (200,), 20)


@pytest.mark.parametrize(
    ("raw", "outcome", "expected"),
    [
        (signals(), Outcome.ALLOW, BaselineWrite.ADD),
        (signals(), Outcome.STEP_UP, BaselineWrite.HOLD),
        (signals(), Outcome.DENY, None),
        (signals(), Outcome.MANUAL_REVIEW, None),
        (signals(source="scenario", scenario="travel"), Outcome.ALLOW, None),
        (signals(typing=None), Outcome.ALLOW, None),
        (_typing(200, pasted=True), Outcome.ALLOW, None),
    ],
)
def test_what_feeds_the_baseline(
    raw: dict[str, Any], outcome: Outcome, expected: BaselineWrite | None
) -> None:
    assert baseline_write(AppSignals.model_validate(raw), outcome) is expected


def test_no_app_signals_never_feed_the_baseline() -> None:
    assert baseline_write(None, Outcome.ALLOW) is None


# --- each rule ------------------------------------------------------------------------------


def test_a_steady_customer_on_a_known_context_fires_nothing() -> None:
    result = _run(_event(_typing(205)), BASELINE)
    assert result.fired == ()
    assert result.cadence_z == 0.2
    assert (result.sample_size, result.baseline_count, result.baseline_available) == (8, 5, True)
    assert result.pix_count_1h is None


@pytest.mark.parametrize("mean", [261, 139])
def test_a_cadence_three_stdevs_away_either_way_is_an_anomaly(mean: int) -> None:
    result = _run(_event(_typing(mean)), BASELINE)
    assert [c for c, _ in result.fired] == ["TYPING_CADENCE_ANOMALY"]
    assert result.cadence_z is not None
    assert abs(result.cadence_z) >= 3


def test_under_three_is_not_an_anomaly() -> None:
    # (258 - 200) / 20 = 2.9
    assert _codes(_event(_typing(258)), BASELINE) == []


def test_fewer_than_k_samples_is_no_baseline_and_scored() -> None:
    result = app_points(_event(_typing(900)), None, AppView(CadenceView(True, STEADY[:4])), RULES)
    assert [c for c, _ in result.fired] == ["BEHAVIOR_NO_BASELINE"]
    assert dict(result.fired)["BEHAVIOR_NO_BASELINE"] > 0
    assert (result.cadence_z, result.baseline_count) == (None, 4)


def test_a_store_that_did_not_answer_is_unavailable_never_safe() -> None:
    for view in (AppView(CadenceView.unavailable()), AppView()):
        result = _run(_event(), view)
        assert [c for c, _ in result.fired] == ["BEHAVIOR_BASELINE_UNAVAILABLE"]
        assert result.baseline_available is False
        assert result.baseline_count is None


def test_a_pasted_password_is_scored_a_pasted_amount_is_not() -> None:
    assert _codes(_event(_typing(200, pasted=True)), BASELINE) == ["TYPING_PASTED_CREDENTIAL"]
    amount = _typing(200, pasted=True, field="pix_amount")
    assert _codes(_event(amount), BASELINE) == []


def test_no_typing_reads_and_adds_nothing() -> None:
    result = _run(_event(signals(typing=None)), AppView())
    assert result.fired == ()
    assert (result.sample_size, result.baseline_available) == (None, None)


def test_a_wifi_the_customer_never_used_is_new() -> None:
    unknown = _habitual(networks_90d=("wifi:ffffffffffffffff",))
    assert _codes(_event(_typing(200)), BASELINE, unknown) == ["WIFI_NEW_NETWORK"]
    # Unknown history (no subject, store down): no points here, other rules cover it.
    assert app_points(_event(_typing(200)), None, BASELINE, RULES).fired == ()
    # Cellular, or Wi-Fi without a hash (iOS): nothing to compare.
    cellular = with_section("network", kind="cellular", wifi_hash=None)
    assert _codes(_event(cellular), BASELINE, unknown) == []
    no_hash = with_section("network", wifi_hash=None)
    assert _codes(_event(no_hash), BASELINE, unknown) == []


def test_app_device_flags_are_scored() -> None:
    emulator = {**with_section("device", physical=False), "typing": None}
    rooted = {**with_section("device", rooted=True), "typing": None}
    unknown = {**with_section("device", physical=None, rooted=None), "typing": None}
    assert _codes(_event(emulator), AppView()) == ["APP_DEVICE_EMULATOR"]
    assert _codes(_event(rooted), AppView()) == ["APP_DEVICE_ROOTED"]
    assert _codes(_event(unknown), AppView()) == []
    assert _codes(_event(signals(typing=None, device=None)), AppView()) == []


def test_a_denied_permission_adds_no_points_and_keeps_trust_off() -> None:
    denied = signals(geo={"geohash": None, "permission": "denied"}, typing=None)
    event = _event(denied)
    assert event.location is None
    assert _codes(event, AppView()) == []
    assessment = score_v2(event, _signals(), _habitual(), RULES_V4, AppView())
    assert HABITUAL_CONTEXT not in assessment.reason_codes


@pytest.mark.parametrize(("count", "fires"), [(None, False), (2, False), (3, True), (7, True)])
def test_pix_velocity_counts_the_last_hour(count: int | None, fires: bool) -> None:
    event = make_event(use_case=UseCase.PIX, value_brl=Decimal("50.00"))
    result = app_points(event, None, AppView(pix_count_1h=count), RULES)
    assert ("PIX_VELOCITY_1H" in dict(result.fired)) is fires
    assert result.pix_count_1h == count


def test_pix_velocity_is_only_for_pix() -> None:
    result = app_points(make_event(), None, AppView(pix_count_1h=9), RULES)
    assert result.fired == ()
    assert result.pix_count_1h is None


def test_a_scenario_event_is_scored_like_any_other() -> None:
    raw = with_section("device", physical=False)
    scenario = {**raw, "source": "scenario", "scenario": "new_wifi", "typing": None}
    assert _codes(_event(scenario), AppView()) == ["APP_DEVICE_EMULATOR"]


def test_the_section_keeps_results_only() -> None:
    result = _run(_event(_typing(261, pasted=True)), BASELINE)
    assert result.section(RULES) == {
        "weights": "provisional",
        "cadence_z": 3.0,
        "sample_size": 8,
        "baseline_count": 5,
        "baseline_available": True,
        "pix_count_1h": None,
        "reason_codes": ["TYPING_CADENCE_ANOMALY", "TYPING_PASTED_CREDENTIAL"],
    }
    approved = RULES.model_copy(update={"provisional": False})
    assert result.section(approved)["weights"] == "approved"


# --- scorer v4 ------------------------------------------------------------------------------


def test_v4_is_v3_plus_the_app_rules() -> None:
    assert RULES_V4.version == "rules-v4"
    assert RULES_V4.base == RULES_V3.base
    assert RULES_V4.behavior == RULES_V3.behavior
    assert RULES_V4.app is RULES
    assert RULES.provisional
    assert RULES_V3.app is None
    v3, v4 = RULES_V3.habitual, RULES_V4.habitual
    assert v3 is not None
    assert v4 is not None
    assert v4.blocked_by == v3.blocked_by | {"APP_DEVICE_EMULATOR", "APP_DEVICE_ROOTED"}
    assert v4.model_dump(exclude={"blocked_by"}) == v3.model_dump(exclude={"blocked_by"})


def test_v4_scores_like_v3_without_app_signals() -> None:
    event = make_event(timestamp=AS_OF, device_id=DEVICE, network_id=WIFI, location=HOME)
    v3 = score_v2(event, _signals(), _habitual(), RULES_V3)
    v4, app = score_with_app(event, _signals(), _habitual(), RULES_V4, AppView())
    assert (v4.score, v4.reason_codes) == (v3.score, v3.reason_codes)
    assert v4.scorer_version == "rules-v4"
    assert app is not None
    assert app.fired == ()
    assert score_with_app(event, _signals(), _habitual(), RULES_V3)[1] is None


def test_v4_keeps_the_habitual_reduction_on_a_clean_app_login() -> None:
    assessment = score_v2(_event(_typing(200)), _signals(), _habitual(), RULES_V4, BASELINE)
    assert HABITUAL_CONTEXT in assessment.reason_codes


@pytest.mark.parametrize("section", [{"physical": False}, {"rooted": True}])
def test_app_emulator_or_root_switch_the_trust_rule_off(section: dict[str, Any]) -> None:
    event = _event({**with_section("device", **section), "typing": None})
    v3 = score_v2(event, _signals(), _habitual(), RULES_V3)
    v4 = score_v2(event, _signals(), _habitual(), RULES_V4, AppView())
    assert HABITUAL_CONTEXT in v3.reason_codes
    assert HABITUAL_CONTEXT not in v4.reason_codes
    assert v4.score > v3.score


def test_app_codes_are_never_a_hard_block() -> None:
    for floor in SECURITY_FLOORS.values():
        assert not floor.block_on_reasons.intersection(APP_REASON_CODES)


def test_every_app_rule_has_points() -> None:
    weights = RULES.model_dump()
    for name in (code.lower() for code in APP_REASON_CODES):
        assert weights[name] > 0
