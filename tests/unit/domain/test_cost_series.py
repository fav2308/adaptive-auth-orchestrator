"""Cost explorer (ADR-0047): a budget month by day, cost center and item. SYNTHETIC."""

from datetime import UTC, date, datetime
from decimal import Decimal

from orchestrator.domain.cost_series import (
    CenterDay,
    DailyCost,
    Overrun,
    category_days,
    center_series,
    cost_explorer,
    item_costs,
    month_days,
    overrun,
)
from orchestrator.domain.enums import CostCategory
from orchestrator.domain.overview import burn

# 2026-12-10 15:00 in Brasília: ten days of December have begun.
NOW = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)


def _row(
    day: int,
    cost_center: str = "CC-1000",
    total: str = "1.00",
    *,
    category: CostCategory = CostCategory.ENRICHMENT,
    item: str = "device_lookup",
    provider: str = "device-sim",
    events: int = 1,
) -> DailyCost:
    return DailyCost(
        day=date(2026, 12, day),
        cost_center=cost_center,
        category=category,
        item=item,
        provider=provider,
        events=events,
        total_brl=Decimal(total),
    )


def test_month_days_and_category_split() -> None:
    days = month_days("2026-12", NOW)
    assert len(days) == 10 and days[0] == date(2026, 12, 1) and days[-1] == date(2026, 12, 10)
    split = category_days(
        [_row(1, total="2"), _row(1, total="3", category=CostCategory.FACTOR), _row(31)],
        days,
    )
    assert split[0].total_brl == Decimal("5.0000")
    assert split[0].by_category[CostCategory.FACTOR] == Decimal("3.0000")
    assert split[0].by_category[CostCategory.LLM] == 0
    assert split[1].total_brl == 0
    assert len(split) == 10  # a row outside the elapsed days is not drawn


def _days(*amounts: str) -> list[CenterDay]:
    return [
        CenterDay(day=date(2026, 12, i + 1), spent_brl=Decimal(a)) for i, a in enumerate(amounts)
    ]


def test_overrun_reached_forecast_within_and_no_budget() -> None:
    spent = _days("40", "40", "40")  # 120 over three days, at 2026-12-03
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    pace = burn(Decimal("120"), Decimal("100"), "2026-12", now)
    assert overrun(Decimal("100"), spent, pace, "2026-12") == (Overrun.REACHED, date(2026, 12, 3))

    pace = burn(Decimal("120"), Decimal("1000"), "2026-12", now)  # 40 a day: day 26 passes 1000
    assert overrun(Decimal("1000"), spent, pace, "2026-12") == (
        Overrun.FORECAST,
        date(2026, 12, 26),
    )
    pace = burn(Decimal("120"), Decimal("2000"), "2026-12", now)  # 1240 by month end
    assert overrun(Decimal("2000"), spent, pace, "2026-12") == (Overrun.WITHIN, None)
    assert overrun(None, spent, pace, "2026-12") == (Overrun.NO_BUDGET, None)
    assert overrun(Decimal(0), spent, pace, "2026-12") == (Overrun.NO_BUDGET, None)

    idle = burn(Decimal(0), Decimal("10"), "2026-12", now)
    assert overrun(Decimal("10"), _days("0", "0", "0"), idle, "2026-12") == (Overrun.WITHIN, None)
    closed = burn(Decimal("5"), Decimal("10"), "2026-11", now)
    assert overrun(Decimal("10"), _days("5"), closed, "2026-11") == (Overrun.WITHIN, None)


def test_center_series_puts_the_riskiest_first() -> None:
    rows = [
        _row(1, "CC-SAFE", "1"),
        _row(2, "CC-OVER", "60"),
        _row(3, "CC-OVER", "60"),
        _row(5, "CC-PACE", "50"),
        _row(9, "CC-GONE", "7"),  # spend of a cost center without consumers
    ]
    centers = {
        "CC-SAFE": ("cards", Decimal("1000")),
        "CC-OVER": ("payments", Decimal("100")),
        "CC-PACE": ("credit", Decimal("120")),
        "CC-IDLE": ("registry", Decimal("50")),
    }
    series = center_series(rows=rows, centers=centers, period="2026-12", now=NOW)
    assert [(s.cost_center, s.overrun) for s in series] == [
        ("CC-OVER", Overrun.REACHED),
        ("CC-PACE", Overrun.FORECAST),
        ("CC-SAFE", Overrun.WITHIN),
        ("CC-IDLE", Overrun.WITHIN),
        ("CC-GONE", Overrun.NO_BUDGET),
    ]
    over, pace = series[0], series[1]
    assert over.overrun_on == date(2026, 12, 3) and over.spent_brl == Decimal("120.0000")
    assert len(over.days) == 10 and over.days[1].spent_brl == Decimal("60.0000")
    assert pace.burn.per_day_brl == Decimal("5.0000") and pace.overrun_on == date(2026, 12, 25)
    assert series[3].spent_brl == 0 and series[4].business_unit == "unregistered"


def test_item_costs_rank_items_and_average_per_event() -> None:
    rows = [
        _row(
            1,
            total="0.40",
            item="otp_sms",
            provider="otp-sim",
            category=CostCategory.FACTOR,
            events=4,
        ),
        _row(
            2,
            total="0.60",
            item="otp_sms",
            provider="otp-sim",
            category=CostCategory.FACTOR,
            events=6,
        ),
        _row(2, total="3.00", item="face_match", provider="face-sim", category=CostCategory.FACTOR),
    ]
    items = item_costs(rows)
    assert [i.item for i in items] == ["face_match", "otp_sms"]
    otp = items[1]
    assert (otp.events, otp.total_brl, otp.avg_brl) == (10, Decimal("1.0000"), Decimal("0.1000"))
    assert otp.share == Decimal("0.2500")
    assert item_costs([]) == []


def test_cost_explorer_report() -> None:
    report = cost_explorer(
        period="2026-12",
        now=NOW,
        rows=[_row(1, total="2"), _row(4, "CC-2000", "3")],
        centers={"CC-1000": ("cards", Decimal("100")), "CC-2000": ("payments", None)},
    )
    assert (report.days_elapsed, report.days_in_month) == (10, 31)
    assert report.spent_brl == Decimal("5.0000") and report.budget_brl == Decimal("100.0000")
    assert sum((d.total_brl for d in report.days), Decimal(0)) == report.spent_brl
    assert {c.cost_center for c in report.cost_centers} == {"CC-1000", "CC-2000"}
    assert report.items[0].share == Decimal("1.0000")
