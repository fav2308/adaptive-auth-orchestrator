"""Scorer v3: the habitual-context trust rule (ADR-0023) and coarse locations."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.domain.enums import UseCase
from orchestrator.domain.events import CoarseLocation
from orchestrator.domain.features import DeviceUse
from orchestrator.domain.policy import POLICY_V1, evaluate
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.scoring_v2 import (
    HABITUAL_CONTEXT,
    RULES_V2,
    RULES_V3,
    FeatureView,
    is_habitual,
    score_v2,
)
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus, Signals
from tests.factories import make_event
from tests.unit.domain.test_features import AS_OF, device, subject

HOME = CoarseLocation(lat=-23.5, lon=-46.6)
DEVICE = "dev-synthetic-0001"
NETWORK = "net-home"
RULES = RULES_V3.habitual
assert RULES is not None


def _signals(**device_kw: Any) -> Signals:
    data: dict[str, Any] = {"device_id": DEVICE, "trust_score": 0.9, "device_age_days": 400}
    data.update(device_kw)
    return Signals(
        device=DeviceSignals(**data),
        bureau=BureauSignals(kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=900),
        confidence=1.0,
    )


def _view(*, bound_days: int = 60, **subject_kw: Any) -> FeatureView:
    data: dict[str, Any] = {
        "devices_first_seen": (
            DeviceUse(device_id=DEVICE, first_seen_at=AS_OF - timedelta(days=bound_days)),
        ),
        "networks_90d": (NETWORK, "net-work"),
        "places_90d": (HOME,),
    }
    data.update(subject_kw)
    return FeatureView(available=True, subject=subject(**data), device=device())


def _event(**overrides: Any) -> Any:
    data: dict[str, Any] = {
        "timestamp": AS_OF,
        "device_id": DEVICE,
        "network_id": NETWORK,
        "location": CoarseLocation(lat=-23.7, lon=-46.5),  # about 25 km from home
    }
    data.update(overrides)
    return make_event(**data)


def test_coarse_location_is_rounded_and_measured() -> None:
    point = CoarseLocation(lat=-23.5512, lon=-46.6339)
    assert (point.lat, point.lon) == (-23.6, -46.6)
    rio = CoarseLocation(lat=-22.9, lon=-43.2)
    assert 340 < HOME.distance_km(rio) < 370
    assert HOME.distance_km(HOME) == 0
    with pytest.raises(ValidationError):
        CoarseLocation(lat=91, lon=0)


def test_habitual_login_loses_points_but_never_goes_below_zero() -> None:
    event = _event()
    # A new phone (+15) and a location mismatch (+15) on a habitual context: 30 -> 10.
    signals = _signals(device_age_days=3, location_mismatch=True)
    v3 = score_v2(event, signals, _view(), RULES_V3)
    v2 = score_v2(event, signals, _view(), RULES_V2)
    assert v2.score == 30
    assert v3.score == 10
    assert v3.reason_codes[-1] == HABITUAL_CONTEXT
    assert HABITUAL_CONTEXT not in v2.reason_codes
    assert v3.scorer_version == "rules-v3"
    clean = score_v2(event, _signals(), _view(), RULES_V3)
    assert clean.score == 0
    assert clean.reason_codes == (HABITUAL_CONTEXT,)


@pytest.mark.parametrize(
    ("event_kw", "view_kw", "why"),
    [
        ({"network_id": "net-cafe"}, {}, "network never seen"),
        ({"network_id": None}, {}, "no network sent"),
        ({"location": CoarseLocation(lat=-22.9, lon=-43.2)}, {}, "another city"),
        ({"location": None}, {}, "no location sent"),
        ({"device_id": "dev-other"}, {}, "device not used by the subject"),
        ({}, {"bound_days": 29}, "device bound for less than 30 days"),
        ({}, {"places_90d": ()}, "no habitual place yet"),
        ({"use_case": UseCase.PIX, "value_brl": Decimal("10.00")}, {}, "login only"),
    ],
)
def test_each_condition_is_required(
    event_kw: dict[str, Any], view_kw: dict[str, Any], why: str
) -> None:
    event = _event(**event_kw)
    view = _view(**view_kw)
    assert not is_habitual(event, view, RULES), why
    assert HABITUAL_CONTEXT not in score_v2(event, _signals(), view, RULES_V3).reason_codes


def test_unknowns_are_never_habitual() -> None:
    event = _event()
    assert not is_habitual(event, FeatureView.unavailable(), RULES)
    assert not is_habitual(event, FeatureView(available=True, device=device()), RULES)
    old = _view(feature_set_version="features-v1")
    assert not is_habitual(event, old, RULES)


@pytest.mark.parametrize(
    ("signals", "code"),
    [
        (_signals(is_emulator=True), "DEVICE_EMULATOR"),
        (_signals(is_rooted=True), "DEVICE_ROOTED"),
        (
            Signals(
                device=_signals().device,
                bureau=BureauSignals(
                    kyc_status=KycStatus.REJECTED, fraud_flags=0, account_age_days=900
                ),
                confidence=1.0,
            ),
            "KYC_REJECTED",
        ),
    ],
)
def test_strong_signals_switch_the_reduction_off(signals: Signals, code: str) -> None:
    result = score_v2(_event(), signals, _view(), RULES_V3)
    assert code in result.reason_codes
    assert HABITUAL_CONTEXT not in result.reason_codes
    assert result.score == score_v2(_event(), signals, _view(), RULES_V2).score


def test_a_bureau_fraud_flag_does_not_cancel_the_reduction() -> None:
    """Product decision: the flag keeps its own points, the habitual context still counts."""
    signals = Signals(
        device=_signals().device,
        bureau=BureauSignals(kyc_status=KycStatus.VERIFIED, fraud_flags=1, account_age_days=900),
        confidence=1.0,
    )
    result = score_v2(_event(), signals, _view(), RULES_V3)
    assert result.reason_codes == ("FRAUD_FLAGS", HABITUAL_CONTEXT)
    assert result.score == 30 - 20


def test_devices_first_seen_must_be_in_the_past() -> None:
    with pytest.raises(ValidationError, match="devices_first_seen"):
        subject(devices_first_seen=(DeviceUse(device_id="d", first_seen_at=AS_OF),))
    assert subject().first_use("unknown") is None


def test_policy_v3_login_tolerates_a_bureau_outage_but_not_a_device_outage() -> None:
    """ADR-0024: on login, a bureau-only outage (confidence 0.6) is not degraded; a device
    outage (0.4) still is. Other use cases keep 0.7."""
    v3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
    for use_case in set(UseCase) - {UseCase.LOGIN}:
        assert v3.use_cases[use_case] == POLICY_V1.use_cases[use_case]
    login = make_event()

    def run(confidence: float) -> Any:
        return evaluate(login, _assessment(confidence), v3)

    bureau_down = run(0.6)
    assert bureau_down.outcome.value == "allow"
    assert "DEGRADED_SIGNALS" not in bureau_down.reason_codes
    device_down = run(0.4)
    assert device_down.outcome.value == "step_up"
    assert "DEGRADED_SIGNALS" in device_down.reason_codes
    assert evaluate(login, _assessment(0.6), POLICY_V1).outcome.value == "step_up"


def _assessment(confidence: float) -> RiskAssessment:
    return RiskAssessment(
        score=0,
        confidence=confidence,
        reason_codes=(),
        signals_snapshot=_signals(),
        scorer_version="rules-v3",
    )
