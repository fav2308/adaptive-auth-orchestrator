from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from orchestrator.domain.budget import BudgetAlert
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.showback import CSV_COLUMNS, ShowbackLine, build_report, csv_rows
from tests.factories import EVENT_ID


def _line(total: str, over: str = "0", consumer: str = "cards-app") -> ShowbackLine:
    return ShowbackLine(
        consumer_id=consumer,
        use_case=UseCase.LOGIN,
        category=CostCategory.ENRICHMENT,
        item="bureau_check",
        provider="bureau-sim",
        price_version="synthetic-2026-12",
        events=2,
        total_brl=Decimal(total),
        over_budget_brl=Decimal(over),
    )


def _alert(cost_center: str) -> BudgetAlert:
    return BudgetAlert(
        alert_id=uuid4(),
        cost_center=cost_center,
        period="2026-12",
        threshold_pct=80,
        budget_brl=Decimal(1),
        spent_brl=Decimal(1),
        triggered_by_event_id=EVENT_ID,
        raised_at=datetime(2026, 12, 15, tzinfo=UTC),
    )


def test_totals_and_consumption() -> None:
    report = build_report(
        period="2026-12",
        cost_center="CC-4120",
        business_unit="cards",
        budget=Decimal("10"),
        lines=[_line("6.5"), _line("6", over="2.5", consumer="cards-web")],
        alerts=[_alert("CC-4120"), _alert("CC-3300")],
    )
    assert report.spent_brl == Decimal("12.5")
    assert report.over_budget_brl == Decimal("2.5")
    assert report.consumed_pct == Decimal("125.00")
    assert report.remaining_brl == Decimal("-2.5")
    assert [a.cost_center for a in report.alerts] == ["CC-4120"]  # scoped


def test_without_budget_or_spend() -> None:
    empty = build_report(
        period="2026-12",
        cost_center="CC-1",
        business_unit="bu",
        budget=Decimal(5),
        lines=[],
        alerts=[],
    )
    assert str(empty.spent_brl) == "0.0000"
    assert (empty.consumed_pct, empty.remaining_brl) == (Decimal("0.00"), Decimal(5))
    untracked = build_report(
        period="2026-12",
        cost_center="CC-1",
        business_unit="bu",
        budget=None,
        lines=[_line("1")],
        alerts=[],
    )
    assert (untracked.consumed_pct, untracked.remaining_brl) == (None, None)
    zero = build_report(
        period="2026-12",
        cost_center="CC-1",
        business_unit="bu",
        budget=Decimal(0),
        lines=[_line("1")],
        alerts=[],
    )
    assert (zero.consumed_pct, zero.remaining_brl) == (None, Decimal(-1))


def test_csv_rows_use_plain_decimals() -> None:
    report = build_report(
        period="2026-12",
        cost_center="CC-4120",
        business_unit="cards",
        budget=None,
        lines=[_line("0.8600", over="0.4300")],
        alerts=[],
    )
    (row,) = csv_rows(report)
    assert dict(zip(CSV_COLUMNS, row, strict=True)) == {
        "period": "2026-12",
        "cost_center": "CC-4120",
        "business_unit": "cards",
        "consumer_id": "cards-app",
        "use_case": "login",
        "category": "enrichment",
        "item": "bureau_check",
        "provider": "bureau-sim",
        "price_version": "synthetic-2026-12",
        "events": "2",
        "total_brl": "0.8600",
        "over_budget_brl": "0.4300",
    }
