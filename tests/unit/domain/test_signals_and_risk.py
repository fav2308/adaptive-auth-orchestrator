import pytest
from pydantic import ValidationError

from orchestrator.domain.enums import ProviderStatus
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.signals import (
    BureauSignals,
    DeviceSignals,
    KycStatus,
    ProviderOutcome,
    Signals,
)


def _device() -> DeviceSignals:
    return DeviceSignals(device_id="dev-1", trust_score=0.9, device_age_days=120)


def test_signals_not_degraded_when_all_providers_ok() -> None:
    signals = Signals(
        device=_device(),
        bureau=BureauSignals(kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=400),
        providers=(
            ProviderOutcome(provider="device-sim", status=ProviderStatus.OK, latency_ms=20),
            ProviderOutcome(provider="bureau-sim", status=ProviderStatus.OK, latency_ms=40),
        ),
        confidence=1.0,
    )
    assert not signals.degraded


def test_signals_degraded_when_a_provider_failed() -> None:
    signals = Signals(
        device=_device(),
        providers=(
            ProviderOutcome(provider="device-sim", status=ProviderStatus.OK, latency_ms=20),
            ProviderOutcome(provider="bureau-sim", status=ProviderStatus.TIMEOUT, latency_ms=150),
        ),
        confidence=0.5,
    )
    assert signals.degraded


def test_signals_reject_duplicate_providers() -> None:
    outcome = ProviderOutcome(provider="device-sim", status=ProviderStatus.OK, latency_ms=1)
    with pytest.raises(ValidationError, match="only once"):
        Signals(providers=(outcome, outcome), confidence=1.0)


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_confidence_is_bounded(confidence: float) -> None:
    with pytest.raises(ValidationError):
        Signals(confidence=confidence)


def test_risk_assessment_bounds_and_reason_code_format() -> None:
    snapshot = Signals(confidence=1.0)
    ok = RiskAssessment(
        score=42,
        confidence=1.0,
        reason_codes=("DEVICE_NEW",),
        signals_snapshot=snapshot,
        scorer_version="rules-v1",
    )
    assert ok.score == 42
    with pytest.raises(ValidationError):
        RiskAssessment(
            score=101, confidence=1.0, signals_snapshot=snapshot, scorer_version="rules-v1"
        )
    with pytest.raises(ValidationError):
        RiskAssessment(
            score=1,
            confidence=1.0,
            reason_codes=("not a code",),
            signals_snapshot=snapshot,
            scorer_version="rules-v1",
        )
