"""Deterministic, explainable risk scorer (FR-3, ADR-0002).

The score is the capped sum of points of the rules that fired. Each fired rule contributes a
reason code, so every score can be explained and recomputed from ``signals_snapshot`` and
``scorer_version`` alone. Weights are SYNTHETIC placeholders, to be tuned with data.
"""

from decimal import Decimal

from pydantic import BaseModel, Field

from orchestrator.domain.events import AuthEvent
from orchestrator.domain.primitives import BRL, FROZEN, UnitInterval, VersionLabel
from orchestrator.domain.risk import MAX_SCORE, RiskAssessment
from orchestrator.domain.signals import KycStatus, Signals

Points = int


class ScoringRules(BaseModel):
    """Versioned weights of the rule-based scorer."""

    model_config = FROZEN

    version: VersionLabel
    # Device fingerprint
    device_unavailable: Points = Field(ge=0)
    device_emulator: Points = Field(ge=0)
    device_rooted: Points = Field(ge=0)
    device_low_trust: Points = Field(ge=0)
    device_low_trust_below: UnitInterval
    device_new: Points = Field(ge=0)
    device_new_below_days: int = Field(ge=0)
    location_mismatch: Points = Field(ge=0)
    # Bureau / KYC
    bureau_unavailable: Points = Field(ge=0)
    kyc_pending: Points = Field(ge=0)
    kyc_rejected: Points = Field(ge=0)
    fraud_flag_each: Points = Field(ge=0)
    fraud_flags_cap: Points = Field(ge=0)
    account_new: Points = Field(ge=0)
    account_new_below_days: int = Field(ge=0)
    # Event
    high_value: Points = Field(ge=0)
    high_value_from_brl: BRL


RULES_V1 = ScoringRules(
    version="rules-v1",
    device_unavailable=15,
    device_emulator=60,
    device_rooted=20,
    device_low_trust=20,
    device_low_trust_below=0.5,
    device_new=15,
    device_new_below_days=7,
    location_mismatch=15,
    bureau_unavailable=10,
    kyc_pending=15,
    kyc_rejected=40,
    fraud_flag_each=30,
    fraud_flags_cap=90,
    account_new=10,
    account_new_below_days=30,
    high_value=10,
    high_value_from_brl=Decimal("5000.00"),
)


def contributions(
    event: AuthEvent, signals: Signals, rules: ScoringRules = RULES_V1
) -> tuple[tuple[str, Points], ...]:
    """The rules that fired and their points, in a fixed order (before the cap)."""
    fired: list[tuple[str, Points]] = []

    device = signals.device
    if device is None:
        fired.append(("DEVICE_SIGNAL_UNAVAILABLE", rules.device_unavailable))
    else:
        if device.is_emulator:
            fired.append(("DEVICE_EMULATOR", rules.device_emulator))
        if device.is_rooted:
            fired.append(("DEVICE_ROOTED", rules.device_rooted))
        if device.trust_score < rules.device_low_trust_below:
            fired.append(("DEVICE_LOW_TRUST", rules.device_low_trust))
        if device.device_age_days < rules.device_new_below_days:
            fired.append(("DEVICE_NEW", rules.device_new))
        if device.location_mismatch:
            fired.append(("LOCATION_MISMATCH", rules.location_mismatch))

    bureau = signals.bureau
    if bureau is None:
        fired.append(("BUREAU_SIGNAL_UNAVAILABLE", rules.bureau_unavailable))
    else:
        if bureau.kyc_status is KycStatus.PENDING:
            fired.append(("KYC_PENDING", rules.kyc_pending))
        elif bureau.kyc_status is KycStatus.REJECTED:
            fired.append(("KYC_REJECTED", rules.kyc_rejected))
        if bureau.fraud_flags:
            points = min(bureau.fraud_flags * rules.fraud_flag_each, rules.fraud_flags_cap)
            fired.append(("FRAUD_FLAGS", points))
        if bureau.account_age_days < rules.account_new_below_days:
            fired.append(("ACCOUNT_NEW", rules.account_new))

    if event.value_brl is not None and event.value_brl >= rules.high_value_from_brl:
        fired.append(("HIGH_VALUE", rules.high_value))
    return tuple(fired)


def score(event: AuthEvent, signals: Signals, rules: ScoringRules = RULES_V1) -> RiskAssessment:
    """Score an event. Pure and deterministic: same inputs, same output."""
    fired = contributions(event, signals, rules)
    total = min(sum(points for _, points in fired), MAX_SCORE)
    return RiskAssessment(
        score=total,
        confidence=signals.confidence,
        reason_codes=tuple(code for code, points in fired if points > 0),
        signals_snapshot=signals,
        scorer_version=rules.version,
    )
