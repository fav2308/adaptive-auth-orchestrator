from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from uuid import UUID, uuid4

import pytest

from orchestrator.domain.budget import (
    BUDGET_TIMEZONE,
    apply_budgets,
    budget_audit,
    budget_period,
    period_bounds,
)
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory
from tests.factories import EVENT_ID, FIXED_NOW, make_context

_ids = count(1)


def _id() -> UUID:
    return UUID(int=next(_ids))


def _cost(amount: str, *, cost_center: str = "CC-4120", at: datetime = FIXED_NOW) -> CostEvent:
    return CostEvent(
        cost_event_id=uuid4(),
        context=make_context(cost_center=cost_center),
        category=CostCategory.ENRICHMENT,
        item="bureau_check",
        provider="bureau-sim",
        unit_cost_brl=Decimal(amount),
        cost_brl=Decimal(amount),
        price_version="v",
        triggered_by_event_id=EVENT_ID,
        timestamp=at,
    )


def _apply(
    events: list[CostEvent],
    *,
    budget: str | None = "10",
    spent: str = "0",
    raised: frozenset[tuple[str, str, int]] = frozenset(),
) -> tuple[tuple[CostEvent, ...], tuple]:  # type: ignore[type-arg]
    budgets = {"CC-4120": Decimal(budget) if budget is not None else None}
    return apply_budgets(
        events, budgets, {("CC-4120", "2026-12"): Decimal(spent)}, raised, _id, FIXED_NOW
    )


def test_month_is_brasilia_calendar_month() -> None:
    assert budget_period(datetime(2026, 12, 1, 2, 59, tzinfo=UTC)) == "2026-11"  # 23:59 BRT
    assert budget_period(datetime(2026, 12, 1, 3, 0, tzinfo=UTC)) == "2026-12"
    start, end = period_bounds("2026-12")
    assert start == datetime(2026, 12, 1, tzinfo=BUDGET_TIMEZONE)
    assert end == datetime(2027, 1, 1, tzinfo=BUDGET_TIMEZONE)
    assert end.astimezone(UTC) == datetime(2027, 1, 1, 3, tzinfo=UTC)


def test_below_80_percent_nothing_happens() -> None:
    events, alerts = _apply([_cost("1")], spent="6.9999")
    assert alerts == ()
    assert events[0].over_budget is False


def test_crossing_80_percent_raises_one_alert() -> None:
    events, (alert,) = _apply([_cost("1")], spent="7.5")
    assert (alert.threshold_pct, alert.spent_brl, alert.budget_brl) == (80, Decimal("8.5"), 10)
    assert alert.period == "2026-12"
    assert alert.triggered_by_event_id == EVENT_ID
    assert events[0].over_budget is False


def test_reaching_exactly_the_budget_alerts_but_is_not_over() -> None:
    events, alerts = _apply([_cost("2")], spent="8", raised=frozenset({("CC-4120", "2026-12", 80)}))
    assert [a.threshold_pct for a in alerts] == [100]
    assert events[0].over_budget is False


def test_one_event_can_cross_both_thresholds_and_is_flagged() -> None:
    events, alerts = _apply([_cost("11")])
    assert [a.threshold_pct for a in alerts] == [80, 100]
    assert events[0].over_budget is True


def test_alerts_fire_once_and_later_events_stay_flagged() -> None:
    raised = frozenset({("CC-4120", "2026-12", 80), ("CC-4120", "2026-12", 100)})
    events, alerts = _apply([_cost("1"), _cost("1")], spent="12", raised=raised)
    assert alerts == ()
    assert [e.over_budget for e in events] == [True, True]


def test_running_total_within_one_write() -> None:
    events, alerts = _apply([_cost("5"), _cost("4"), _cost("2")])
    assert [e.over_budget for e in events] == [False, False, True]
    assert [a.spent_brl for a in alerts] == [Decimal(9), Decimal(11)]


def test_untracked_cost_center_is_left_alone() -> None:
    event = _cost("100")
    events, alerts = _apply([event], budget=None)
    assert events == (event,)
    assert alerts == ()


def test_a_new_month_starts_from_zero() -> None:
    january = datetime(2027, 1, 2, tzinfo=UTC)
    events, alerts = _apply([_cost("1", at=january)], spent="50")
    assert alerts == ()
    assert events[0].over_budget is False


def test_audit_section() -> None:
    events, alerts = _apply([_cost("11")])
    section = budget_audit(events, alerts)
    assert section == {
        "over_budget_cost_event_ids": [str(events[0].cost_event_id)],
        "alerts": [
            {
                "cost_center": "CC-4120",
                "period": "2026-12",
                "threshold_pct": pct,
                "budget_brl": "10",
                "spent_brl": "11",
            }
            for pct in (80, 100)
        ],
    }


def test_alert_period_must_be_a_month() -> None:
    _, (alert, _) = _apply([_cost("11")])
    with pytest.raises(ValueError, match="pattern"):
        alert.model_validate({**alert.model_dump(), "period": "2026-13"})
