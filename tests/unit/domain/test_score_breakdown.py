"""Score breakdown: recomputed from the snapshot, shown only when it reproduces the score."""

from decimal import Decimal

from orchestrator.domain.case_history import HistoryItem, summarize
from orchestrator.domain.review import Verdict
from orchestrator.domain.risk import MAX_SCORE
from orchestrator.domain.score_breakdown import breakdown
from orchestrator.domain.scoring import RULES_V1, contributions, score
from orchestrator.domain.signals import BureauSignals, DeviceSignals, KycStatus, Signals
from tests.factories import make_event


def _signals(**device: object) -> Signals:
    return Signals(
        device=DeviceSignals.model_validate(
            {
                "device_id": "dev-synthetic-0001",
                "trust_score": 0.9,
                "is_emulator": False,
                "is_rooted": False,
                "device_age_days": 400,
                "location_mismatch": False,
                **device,
            }
        ),
        bureau=BureauSignals(kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=900),
        confidence=1.0,
    )


def test_breakdown_reproduces_the_recorded_score() -> None:
    event = make_event(value_brl=Decimal("9000.00"))
    signals = _signals(is_rooted=True, device_age_days=2)
    assessment = score(event, signals)
    result = breakdown(event, assessment)
    assert result is not None
    assert [(c.reason_code, c.points) for c in result.contributions] == [
        ("DEVICE_ROOTED", RULES_V1.device_rooted),
        ("DEVICE_NEW", RULES_V1.device_new),
        ("HIGH_VALUE", RULES_V1.high_value),
    ]
    assert result.raw_total == result.score == assessment.score == 45
    assert not result.capped
    assert result.cap == MAX_SCORE


def test_capped_score_says_so() -> None:
    event = make_event()
    signals = _signals(is_emulator=True, is_rooted=True, trust_score=0.1, device_age_days=1)
    signals = signals.model_copy(
        update={
            "bureau": BureauSignals(
                kyc_status=KycStatus.REJECTED, fraud_flags=3, account_age_days=1
            )
        }
    )
    assessment = score(event, signals)
    result = breakdown(event, assessment)
    assert result is not None
    assert result.capped
    assert result.raw_total > MAX_SCORE == result.score


def test_no_breakdown_when_it_cannot_be_reproduced() -> None:
    event = make_event()
    assessment = score(event, _signals(is_rooted=True))
    assert breakdown(event, assessment.model_copy(update={"scorer_version": "rules-v9"})) is None
    assert breakdown(event, assessment.model_copy(update={"score": assessment.score + 1})) is None
    assert breakdown(event, assessment.model_copy(update={"reason_codes": ()})) is None


def test_score_is_unchanged_by_the_refactor() -> None:
    event = make_event(value_brl=Decimal("5000.00"))
    signals = _signals(location_mismatch=True)
    fired = contributions(event, signals)
    assert score(event, signals).score == sum(points for _, points in fired)


def test_history_summary_counts_outcomes_verdicts_and_devices() -> None:
    def item(outcome: str, verdict: Verdict | None) -> HistoryItem:
        return HistoryItem.model_validate(
            {
                "event_id": "0b1c2d3e-4f50-4a6b-8c7d-9e0f1a2b3c4d",
                "decided_at": "2026-12-17T13:00:00Z",
                "consumer_id": "pix-app",
                "use_case": "pix",
                "channel": "app",
                "value_brl": None,
                "outcome": outcome,
                "score": 10,
                "reason_codes": [],
                "same_device": True,
                "verdict": verdict,
            }
        )

    summary = summarize(
        [item("allow", None), item("manual_review", Verdict.FRAUD), item("allow", None)],
        ["dev-a", "dev-a", "dev-b"],
    )
    assert summary.decisions == 3
    assert summary.by_outcome == {"allow": 2, "manual_review": 1}
    assert summary.verdicts == {"fraud": 1}
    assert summary.devices == 2
