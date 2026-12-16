from decimal import Decimal

import pytest

from orchestrator.domain.enums import UseCase
from orchestrator.domain.risk import MAX_SCORE
from orchestrator.domain.scoring import score
from orchestrator.domain.scoring_v2 import RULES_V2, FeatureView, behavior_points, score_v2
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus, Signals
from tests.factories import make_event
from tests.unit.domain.test_features import device, subject

CLEAN = Signals(
    device=DeviceSignals(device_id="dev-1", trust_score=0.9, device_age_days=400),
    bureau=BureauSignals(kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=900),
    confidence=0.75,
)
B = RULES_V2.behavior


def _known(**subject_kw: object) -> FeatureView:
    return FeatureView(available=True, subject=subject(**subject_kw), device=device())


def _codes(
    view: FeatureView, use_case: UseCase = UseCase.LOGIN, value: str | None = None
) -> set[str]:
    event = make_event(use_case=use_case, value_brl=Decimal(value) if value else None)
    return {code for code, _ in behavior_points(event, view, B)}


def test_quiet_history_adds_nothing_to_v1() -> None:
    event = make_event()
    v2 = score_v2(event, CLEAN, _known())
    v1 = score(event, CLEAN, RULES_V2.base)
    assert v2.score == v1.score == 0
    assert v2.reason_codes == ()
    assert v2.scorer_version == "rules-v2"
    assert v2.confidence == v1.confidence
    assert v2.signals_snapshot == CLEAN


def test_v1_reasons_come_first_and_points_add_up() -> None:
    signals = CLEAN.model_copy(update={"device": None})
    event = make_event()
    v2 = score_v2(event, signals, _known(events_24h=12, events_7d=12, events_30d=12))
    assert v2.reason_codes == ("DEVICE_SIGNAL_UNAVAILABLE", "VELOCITY_24H")
    assert v2.score == RULES_V2.base.device_unavailable + B.velocity_24h


def test_unavailable_store_is_not_safe() -> None:
    assert behavior_points(make_event(), FeatureView.unavailable(), B) == [
        ("FEATURES_UNAVAILABLE", B.features_unavailable)
    ]
    assert score_v2(make_event(), CLEAN, FeatureView.unavailable()).score > 0


def test_features_of_another_version_count_as_unavailable() -> None:
    view = FeatureView(
        available=True, subject=subject(feature_set_version="features-v0"), device=device()
    )
    assert _codes(view) == {"FEATURES_UNAVAILABLE"}


def test_no_history_is_not_safe() -> None:
    assert _codes(FeatureView(available=True)) == {"SUBJECT_NO_HISTORY", "DEVICE_NO_HISTORY"}


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"events_24h": 10, "events_7d": 10, "events_30d": 10}, "VELOCITY_24H"),
        ({"distinct_devices_30d": 4}, "MANY_DEVICES_30D"),
        ({"new_devices_7d": 2}, "NEW_DEVICES_7D"),
    ],
)
def test_subject_rules_fire_at_their_threshold(overrides: dict[str, int], code: str) -> None:
    assert _codes(_known(**overrides)) == {code}
    below = {key: value - 1 for key, value in overrides.items()}
    assert _codes(_known(**below)) == set()


def test_pix_burst_and_value_far_above_history() -> None:
    burst = {"pix_count_24h": 4, "pix_count_90d": 6, "pix_total_24h_brl": Decimal("400")}
    assert _codes(_known(**burst), UseCase.PIX, "36.01") == {"PIX_BURST_24H", "PIX_ABOVE_P95"}
    # Exactly 3 x the p95 (12.00) does not fire.
    assert _codes(_known(**burst), UseCase.PIX, "36.00") == {"PIX_BURST_24H"}
    # Too little history to judge the amount.
    assert _codes(_known(pix_count_90d=4), UseCase.PIX, "999") == set()
    # Pix rules only apply to Pix.
    assert _codes(_known(**burst), UseCase.LOGIN) == set()


def test_first_pix_in_90_days() -> None:
    view = _known(
        pix_count_24h=0, pix_total_24h_brl=Decimal(0), pix_count_90d=0, pix_p95_90d_brl=None
    )
    assert _codes(view, UseCase.PIX, "50") == {"PIX_FIRST_TIME"}


def test_profile_and_credit_rules_follow_the_use_case() -> None:
    busy = _known(profile_changes_7d=2, credit_requests_7d=3)
    assert _codes(busy, UseCase.PROFILE_CHANGE) == {"PROFILE_CHANGES_7D"}
    assert _codes(busy, UseCase.CREDIT_REQUEST) == {"CREDIT_REQUESTS_7D"}
    assert _codes(busy, UseCase.LOGIN) == set()


def test_device_farm() -> None:
    farm = FeatureView(
        available=True,
        subject=subject(),
        device=device(distinct_subjects_30d=8, credit_requests_7d=13),
    )
    assert _codes(farm) == {"DEVICE_SHARED_30D"}
    assert _codes(farm, UseCase.CREDIT_REQUEST) == {"DEVICE_SHARED_30D", "DEVICE_CREDIT_7D"}


def test_score_is_capped() -> None:
    signals = CLEAN.model_copy(
        update={
            "bureau": BureauSignals(
                kyc_status=KycStatus.REJECTED, fraud_flags=5, account_age_days=1
            )
        }
    )
    view = FeatureView(
        available=True,
        subject=subject(
            events_24h=20,
            events_7d=20,
            events_30d=20,
            distinct_devices_30d=6,
            new_devices_7d=4,
            credit_requests_7d=5,
        ),
        device=device(distinct_subjects_30d=9, credit_requests_7d=9),
    )
    assert score_v2(make_event(use_case=UseCase.CREDIT_REQUEST), signals, view).score == MAX_SCORE
