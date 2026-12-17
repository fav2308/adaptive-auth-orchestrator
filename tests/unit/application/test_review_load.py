"""Review queue load by hour from a lake replay (ADR-0034, step 3)."""

from datetime import UTC, datetime, timedelta

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.policy_registry_memory import synthetic_policies
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.backtest import SCORERS, Backtester, Candidate, Replayed
from orchestrator.application.review_load import (
    MAX_REPLAYED_ANALYSTS,
    ReviewLoadCollector,
    build_review_load,
    render_review_load,
)
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, Outcome, UseCase
from orchestrator.domain.pix_review import PixReviewDeadline
from orchestrator.ports.backtest import LabeledEvent
from tests.factories import FIXED_NOW
from tests.unit.application.test_backtest import END, ITEMS, START, _item, _Source

RULE = PixReviewDeadline()
#: 03:00 UTC is 00:00 in Brasília (night: 60 minutes); 15:00 UTC is 12:00 (day: 30).
DAY_START = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)


def _replayed(
    hours: float, outcome: Outcome, *, use_case: UseCase = UseCase.PIX, fraud: bool = True
) -> Replayed:
    item = _item(0, use_case=use_case, value="100.00", fraud=fraud)
    event = item.event.model_copy(update={"timestamp": DAY_START + timedelta(hours=hours)})
    item = LabeledEvent(event=event, signals=item.signals, is_fraud=fraud, scenario="x")
    decision = Decision(
        event_id=event.event_id,
        outcome=outcome,
        required_assurance=AssuranceLevel.NONE,
        selected_factor=None,
        policy_version="policy-v5",
        reason_codes=(),
    )
    return Replayed("c", item, decision, to_review=outcome is Outcome.MANUAL_REVIEW)


def _collect(*replayed: Replayed) -> ReviewLoadCollector:
    collector = ReviewLoadCollector("c")
    for r in replayed:
        collector(r)
    return collector


def test_held_pix_by_brasilia_hour_and_burst() -> None:
    burst = [_replayed(0.01 * i, Outcome.MANUAL_REVIEW) for i in range(9)]  # 00h, one burst
    collector = _collect(
        *burst,
        _replayed(12, Outcome.MANUAL_REVIEW, fraud=False),  # 12h, legitimate
        _replayed(24 + 12, Outcome.MANUAL_REVIEW),  # 12h the next day
        _replayed(13, Outcome.MANUAL_REVIEW, use_case=UseCase.CREDIT_REQUEST),  # no deadline
        _replayed(13, Outcome.ALLOW),  # not reviewed
        Replayed("other", burst[0].item, burst[0].decision, to_review=True),  # other candidate
    )
    end = DAY_START + timedelta(days=2)
    report = build_review_load(
        collector, RULE, start=DAY_START, end=end, handle_minutes=10, service_level=0.95
    )
    assert (report.days, report.held_pix, report.legit_held_pix) == (2, 11, 1)
    assert report.other_reviews == 1
    midnight, noon = report.hours[0], report.hours[12]
    assert (midnight.deadline_minutes, noon.deadline_minutes) == (60, 30)
    assert (midnight.held_pix, midnight.held_pix_per_day, midnight.held_pix_peak) == (9, 4.5, 9)
    assert (noon.held_pix, noon.legit_held_pix, noon.held_pix_peak) == (2, 1, 1)
    assert report.hours[13].other_reviews_per_day == 0.5
    # 4.5 an hour on average (0.75 Erlang) needs 2 for 95%; 9 in one hour needs 3.
    assert (midnight.analysts_at_mean, midnight.analysts_at_peak) == (2, 3)
    assert (report.analyst_hours_at_mean, report.analyst_hours_at_peak) == (3, 4)
    # Replay: one analyst decides 6 of the 9 in the hour (10 minutes each); two decide all.
    levels = [(s.analysts, s.expired, s.legit_expired) for s in report.staff_levels]
    assert levels == [(1, 3, 0), (2, 0, 0)]
    assert midnight.expired_by_staff == [3, 0]
    assert noon.expired_by_staff == [0, 0]
    assert report.recommended_staff is not None
    assert report.recommended_staff.analysts == 2
    text = render_review_load(report)
    assert "2 analyst(s) on duty around the clock meet 95%" in text
    assert "| 1 | 72.7% | 3 | 0 |" in text
    assert "| 00h | 60 min | 4.50 | 9 | 2 | 3 | 3 | 0 | 0.00 |" in text
    assert "| Expired (1) | Expired (2) |" in text


def test_no_held_pix_and_no_staffing_that_meets_the_level() -> None:
    empty = build_review_load(
        _collect(), RULE, start=DAY_START, end=DAY_START, handle_minutes=10, service_level=0.9
    )
    assert (empty.days, empty.staff_levels, empty.recommended_staff) == (1, [], None)
    assert "Replay" not in render_review_load(empty)

    burst = [_replayed(0, Outcome.MANUAL_REVIEW) for _ in range(40)]  # 40 at once, 30 min
    report = build_review_load(
        _collect(*burst),
        PixReviewDeadline(night_minutes=30),
        start=DAY_START,
        end=DAY_START + timedelta(days=1),
        handle_minutes=30,
        service_level=0.99,
    )
    assert len(report.staff_levels) == MAX_REPLAYED_ANALYSTS
    assert report.recommended_staff is None
    assert f"no staffing up to {MAX_REPLAYED_ANALYSTS} meets 99%" in render_review_load(report)


def test_the_backtester_reports_every_decision_to_its_observer() -> None:
    seen: list[Replayed] = []
    policies = {p.version: p for p in synthetic_policies()}
    candidates = [
        Candidate(SCORERS["rules-v1"], policies["policy-v1"]),
        Candidate(SCORERS["rules-v3"], policies["policy-v5"]),
    ]
    Backtester(
        _Source(ITEMS), SYNTHETIC_CONSUMERS, synthetic_price_catalog(), observer=seen.append
    ).run(candidates, START, END, priced_at=FIXED_NOW)
    assert len(seen) == len(ITEMS) * 2
    assert {r.candidate for r in seen} == {"rules-v1+policy-v1", "rules-v3+policy-v5"}
