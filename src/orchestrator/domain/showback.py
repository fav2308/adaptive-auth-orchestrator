"""Showback: what a cost center spent in a budget month, and against which budget (FR-9).

A report is scoped to **one cost center**: the one of the calling consumer. It lists every
consumer of that cost center, so the owner of the budget sees all that counts against it.
Amounts are Decimal BRL; nothing is estimated, only cost events actually recorded.
"""

from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from orchestrator.domain.budget import BudgetAlert, Period
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.primitives import BRL, FROZEN, Identifier, VersionLabel

_CENTS = Decimal("0.01")
_MONEY_PLACES = Decimal("0.0001")


def _money(value: Decimal | None) -> Decimal | None:
    """Every amount leaves with 4 places, like NUMERIC(12,4), whatever the backend."""
    return None if value is None else value.quantize(_MONEY_PLACES)


class ShowbackLine(BaseModel):
    """Recorded cost of one consumer, use case and billable item at one price version."""

    model_config = FROZEN

    consumer_id: Identifier
    use_case: UseCase
    category: CostCategory
    item: Identifier
    provider: Identifier
    price_version: VersionLabel
    events: int = Field(ge=1)
    total_brl: BRL
    over_budget_brl: BRL

    _quantize = field_validator("total_brl", "over_budget_brl")(_money)


class ShowbackReport(BaseModel):
    model_config = FROZEN

    period: Period
    cost_center: Identifier
    business_unit: Identifier
    budget_brl: BRL | None
    spent_brl: BRL
    over_budget_brl: BRL
    consumed_pct: Decimal | None
    remaining_brl: Decimal | None
    lines: tuple[ShowbackLine, ...]
    alerts: tuple[BudgetAlert, ...]

    _quantize = field_validator("budget_brl", "spent_brl", "over_budget_brl", "remaining_brl")(
        _money
    )


def build_report(
    *,
    period: str,
    cost_center: str,
    business_unit: str,
    budget: Decimal | None,
    lines: Sequence[ShowbackLine],
    alerts: Sequence[BudgetAlert],
) -> ShowbackReport:
    spent = sum((line.total_brl for line in lines), Decimal(0))
    over = sum((line.over_budget_brl for line in lines), Decimal(0))
    consumed = (spent * 100 / budget).quantize(_CENTS) if budget else None
    return ShowbackReport(
        period=period,
        cost_center=cost_center,
        business_unit=business_unit,
        budget_brl=budget,
        spent_brl=spent,
        over_budget_brl=over,
        consumed_pct=consumed,
        remaining_brl=budget - spent if budget is not None else None,
        lines=tuple(lines),
        alerts=tuple(a for a in alerts if a.cost_center == cost_center),
    )


CSV_COLUMNS: tuple[str, ...] = (
    "period",
    "cost_center",
    "business_unit",
    "consumer_id",
    "use_case",
    "category",
    "item",
    "provider",
    "price_version",
    "events",
    "total_brl",
    "over_budget_brl",
)


def csv_rows(report: ShowbackReport) -> list[list[str]]:
    """One row per line, money as plain decimal strings (no float, no locale)."""
    return [
        [
            report.period,
            report.cost_center,
            report.business_unit,
            line.consumer_id,
            line.use_case.value,
            line.category.value,
            line.item,
            line.provider,
            line.price_version,
            str(line.events),
            str(line.total_brl),
            str(line.over_budget_brl),
        ]
        for line in report.lines
    ]
