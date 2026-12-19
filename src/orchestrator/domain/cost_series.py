"""Cost explorer of FinOps (ADR-0047): a budget month day by day, per cost center and item.

Pure functions over the recorded cost events, grouped by the ledger per Brasília day, cost
center, category, item and provider. Nothing is estimated except the forecast, which says so:

* **series**: spend per day, split by category (factor, enrichment, LLM);
* **cost centers**: each one's spend per day against its budget, with a straight-line
  forecast (the month's spend per elapsed day, as the overview's burn rate, ADR-0046) and the
  day the budget was or will be passed;
* **items**: what each billable item cost in the month (events, total, average per event,
  share of the month), so the cost of each factor can be compared.
"""

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, Field

from orchestrator.domain.budget import Period, period_bounds
from orchestrator.domain.enums import CostCategory
from orchestrator.domain.overview import Burn, burn, days_elapsed
from orchestrator.domain.primitives import BRL, FROZEN, Identifier

_MONEY = Decimal("0.0001")
_RATE = Decimal("0.0001")
_ZERO = Decimal(0).quantize(_MONEY)


class DailyCost(BaseModel):
    """Cost events of one Brasília day, cost center, category, item and provider."""

    model_config = FROZEN

    day: date
    cost_center: Identifier
    category: CostCategory
    item: Identifier
    provider: Identifier
    events: int = Field(ge=1)
    total_brl: BRL


class CategoryDay(BaseModel):
    model_config = FROZEN

    day: date
    total_brl: BRL
    by_category: dict[CostCategory, BRL]


class CenterDay(BaseModel):
    model_config = FROZEN

    day: date
    spent_brl: BRL


class Overrun(StrEnum):
    #: The month's spend already went above the budget.
    REACHED = "reached"
    #: At the month's pace, the spend passes the budget before the month ends.
    FORECAST = "forecast"
    WITHIN = "within"
    NO_BUDGET = "no_budget"


class CenterSeries(BaseModel):
    model_config = FROZEN

    cost_center: Identifier
    business_unit: Identifier
    budget_brl: BRL | None
    spent_brl: BRL
    burn: Burn
    overrun: Overrun
    #: The day the budget was passed (``reached``) or will be at this pace (``forecast``).
    overrun_on: date | None
    days: list[CenterDay]


class ItemCost(BaseModel):
    model_config = FROZEN

    category: CostCategory
    item: Identifier
    provider: Identifier
    events: int = Field(ge=1)
    total_brl: BRL
    avg_brl: BRL
    #: Share of the month's total spend, from 0 to 1.
    share: Decimal


class CostExplorerReport(BaseModel):
    model_config = FROZEN

    period: Period
    generated_at: AwareDatetime
    days_elapsed: int = Field(ge=0)
    days_in_month: int = Field(ge=28)
    spent_brl: BRL
    budget_brl: BRL
    days: list[CategoryDay]
    cost_centers: list[CenterSeries]
    items: list[ItemCost]


def month_days(period: str, now: datetime) -> list[date]:
    """The days of the budget month already begun at ``now``."""
    start, _ = period_bounds(period)
    elapsed, _ = days_elapsed(period, now)
    return [start.date() + timedelta(days=i) for i in range(elapsed)]


def category_days(rows: Iterable[DailyCost], days: list[date]) -> list[CategoryDay]:
    totals: dict[date, dict[CostCategory, Decimal]] = {
        d: dict.fromkeys(CostCategory, Decimal(0)) for d in days
    }
    for row in rows:
        if row.day in totals:
            totals[row.day][row.category] += row.total_brl
    return [
        CategoryDay(
            day=d,
            total_brl=sum(split.values(), Decimal(0)).quantize(_MONEY),
            by_category={c: v.quantize(_MONEY) for c, v in split.items()},
        )
        for d, split in totals.items()
    ]


def overrun(
    budget: Decimal | None,
    days: list[CenterDay],
    projection: Burn,
    period: str,
) -> tuple[Overrun, date | None]:
    """Whether and when the budget is passed: the first day the running total goes above it,
    else the day the month's pace would take it above, if that falls inside the month."""
    if not budget:
        return Overrun.NO_BUDGET, None
    running = Decimal(0)
    for d in days:
        running += d.spent_brl
        if running > budget:
            return Overrun.REACHED, d.day
    per_day = projection.per_day_brl
    if per_day <= 0 or projection.days_elapsed >= projection.days_in_month:
        return Overrun.WITHIN, None
    # The first day index (1-based) whose running total at this pace is above the budget.
    index = int((budget / per_day).to_integral_value(rounding=ROUND_FLOOR)) + 1
    if index > projection.days_in_month:
        return Overrun.WITHIN, None
    start, _ = period_bounds(period)
    return Overrun.FORECAST, start.date() + timedelta(
        days=max(index, projection.days_elapsed + 1) - 1
    )


_RISK = {Overrun.REACHED: 0, Overrun.FORECAST: 1, Overrun.WITHIN: 2, Overrun.NO_BUDGET: 3}


def center_series(
    *,
    rows: Iterable[DailyCost],
    centers: Mapping[str, tuple[str, Decimal | None]],
    period: str,
    now: datetime,
) -> list[CenterSeries]:
    """One series per cost center (``centers``: business unit and budget, by cost center),
    riskiest first: budget passed, then forecast to pass, then by share of budget forecast."""
    days = month_days(period, now)
    spent: dict[str, dict[date, Decimal]] = {cc: {} for cc in centers}
    for row in rows:
        per_day = spent.setdefault(row.cost_center, {})
        per_day[row.day] = per_day.get(row.day, Decimal(0)) + row.total_brl
    result = []
    for cost_center, by_day in spent.items():
        business_unit, budget = centers.get(cost_center, ("unregistered", None))
        series = [CenterDay(day=d, spent_brl=by_day.get(d, _ZERO).quantize(_MONEY)) for d in days]
        total = sum(by_day.values(), Decimal(0)).quantize(_MONEY)
        projection = burn(total, budget, period, now)
        status, on = overrun(budget, series, projection, period)
        result.append(
            CenterSeries(
                cost_center=cost_center,
                business_unit=business_unit,
                budget_brl=budget,
                spent_brl=total,
                burn=projection,
                overrun=status,
                overrun_on=on,
                days=series,
            )
        )
    return sorted(
        result,
        key=lambda c: (
            _RISK[c.overrun],
            -(c.burn.projected_pct or Decimal(0)),
            -c.spent_brl,
            c.cost_center,
        ),
    )


def item_costs(rows: Iterable[DailyCost]) -> list[ItemCost]:
    """Month totals per category, item and provider, most expensive first."""
    groups: dict[tuple[CostCategory, str, str], list[Decimal]] = {}
    for row in rows:
        events_total = groups.setdefault((row.category, row.item, row.provider), [Decimal(0)] * 2)
        events_total[0] += row.events
        events_total[1] += row.total_brl
    month = sum((t for _, t in groups.values()), Decimal(0))
    items = [
        ItemCost(
            category=category,
            item=item,
            provider=provider,
            events=int(events),
            total_brl=total.quantize(_MONEY),
            avg_brl=(total / events).quantize(_MONEY),
            share=(total / month).quantize(_RATE) if month else Decimal(0),
        )
        for (category, item, provider), (events, total) in groups.items()
    ]
    return sorted(items, key=lambda i: (-i.total_brl, i.category, i.item, i.provider))


def cost_explorer(
    *,
    period: str,
    now: datetime,
    rows: Iterable[DailyCost],
    centers: Mapping[str, tuple[str, Decimal | None]],
) -> CostExplorerReport:
    lines = list(rows)
    elapsed, length = days_elapsed(period, now)
    budget = sum((b for _, b in centers.values() if b), Decimal(0))
    return CostExplorerReport(
        period=period,
        generated_at=now,
        days_elapsed=elapsed,
        days_in_month=length,
        spent_brl=sum((r.total_brl for r in lines), Decimal(0)).quantize(_MONEY),
        budget_brl=budget.quantize(_MONEY),
        days=category_days(lines, month_days(period, now)),
        cost_centers=center_series(rows=lines, centers=centers, period=period, now=now),
        items=item_costs(lines),
    )
