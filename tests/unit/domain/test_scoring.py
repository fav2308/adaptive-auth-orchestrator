from decimal import Decimal

import pytest

from orchestrator.domain.enums import UseCase
from orchestrator.domain.scoring import RULES_V1, score
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus, Signals
from tests.factories import make_event


def _device(**kw: object) -> DeviceSignals:
    data: dict[str, object] = {"device_id": "dev-1", "trust_score": 0.9, "device_age_days": 400}
    data.update(kw)
    return DeviceSignals(**data)


def _bureau(**kw: object) -> BureauSignals:
    data: dict[str, object] = {
        "kyc_status": KycStatus.VERIFIED,
        "fraud_flags": 0,
        "account_age_days": 900,
    }
    data.update(kw)
    return BureauSignals(**data)


def _signals(device: DeviceSignals | None = None, bureau: BureauSignals | None = None) -> Signals:
    return Signals(device=device, bureau=bureau, confidence=0.75)


def test_clean_signals_score_zero_without_reasons() -> None:
    result = score(make_event(), _signals(_device(), _bureau()))
    assert result.score == 0
    assert result.reason_codes == ()
    assert result.scorer_version == "rules-v1"
    assert result.confidence == 0.75


@pytest.mark.parametrize(
    ("device", "bureau", "code", "points"),
    [
        (_device(is_emulator=True), _bureau(), "DEVICE_EMULATOR", 60),
        (_device(is_rooted=True), _bureau(), "DEVICE_ROOTED", 20),
        (_device(trust_score=0.3), _bureau(), "DEVICE_LOW_TRUST", 20),
        (_device(device_age_days=2), _bureau(), "DEVICE_NEW", 15),
        (_device(location_mismatch=True), _bureau(), "LOCATION_MISMATCH", 15),
        (None, _bureau(), "DEVICE_SIGNAL_UNAVAILABLE", 15),
        (_device(), _bureau(kyc_status=KycStatus.PENDING), "KYC_PENDING", 15),
        (_device(), _bureau(kyc_status=KycStatus.REJECTED), "KYC_REJECTED", 40),
        (_device(), _bureau(fraud_flags=2), "FRAUD_FLAGS", 60),
        (_device(), _bureau(account_age_days=3), "ACCOUNT_NEW", 10),
        (_device(), None, "BUREAU_SIGNAL_UNAVAILABLE", 10),
    ],
)
def test_each_rule_adds_points_and_reason(
    device: DeviceSignals | None, bureau: BureauSignals | None, code: str, points: int
) -> None:
    result = score(make_event(), _signals(device, bureau))
    assert result.reason_codes == (code,)
    assert result.score == points


def test_fraud_flags_are_capped() -> None:
    result = score(make_event(), _signals(_device(), _bureau(fraud_flags=10)))
    assert result.score == RULES_V1.fraud_flags_cap


def test_high_value_adds_points() -> None:
    event = make_event(use_case=UseCase.PIX, value_brl=Decimal("5000.00"))
    result = score(event, _signals(_device(), _bureau()))
    assert result.reason_codes == ("HIGH_VALUE",)
    below = make_event(use_case=UseCase.PIX, value_brl=Decimal("4999.99"))
    assert score(below, _signals(_device(), _bureau())).score == 0


def test_score_is_capped_at_100_and_keeps_all_reasons() -> None:
    device = _device(is_emulator=True, is_rooted=True, trust_score=0.1, device_age_days=0)
    bureau = _bureau(kyc_status=KycStatus.REJECTED, fraud_flags=5)
    result = score(make_event(), _signals(device, bureau))
    assert result.score == 100
    assert "DEVICE_EMULATOR" in result.reason_codes
    assert "KYC_REJECTED" in result.reason_codes


def test_rules_with_zero_points_emit_no_reason() -> None:
    rules = RULES_V1.model_copy(update={"device_new": 0})
    result = score(make_event(), _signals(_device(device_age_days=0), _bureau()), rules)
    assert result.reason_codes == ()


def test_deterministic_and_reproducible_from_snapshot() -> None:
    event = make_event()
    signals = _signals(_device(is_rooted=True), None)
    first = score(event, signals)
    assert first == score(event, first.signals_snapshot)


def test_single_fraud_flag_reaches_step_up_band() -> None:
    # Policy bands start step-up at 30: one flag alone must never be frictionless.
    result = score(make_event(), _signals(_device(), _bureau(fraud_flags=1)))
    assert result.score >= 30
