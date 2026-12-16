"""Budgets against real Postgres (migrations 0007, 0009): flags, alerts, running totals."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory
from tests.factories import FIXED_NOW, make_context

pytestmark = pytest.mark.integration

BUDGETS = {"CC-4120": Decimal("1.0000")}


def _cost(amount: str = "0.3500", at: datetime = FIXED_NOW) -> CostEvent:
    return CostEvent(
        cost_event_id=uuid4(),
        context=make_context(),
        category=CostCategory.ENRICHMENT,
        item="bureau_check",
        provider="bureau-sim",
        unit_cost_brl=Decimal(amount),
        cost_brl=Decimal(amount),
        price_version="synthetic-2026-12",
        triggered_by_event_id=uuid4(),
        timestamp=at,
    )


async def _record(journal: PostgresDecisionJournal, cost: CostEvent) -> None:
    await journal.record(
        cost_events=(cost,),
        audit_id=uuid4(),
        audit_type="decision",
        event_id=cost.triggered_by_event_id,
        payload={},
        timestamp=cost.timestamp,
        budgets=BUDGETS,
    )


async def test_flags_alerts_and_audit_are_persisted(engine: AsyncEngine) -> None:
    journal, ledger = PostgresDecisionJournal(engine), PostgresCostLedger(engine)
    november = _cost(at=datetime(2026, 12, 1, 2, tzinfo=UTC))  # still November in Brasília
    await _record(journal, november)
    costs = [_cost() for _ in range(4)]  # 0.35 each: 0.35, 0.70, 1.05, 1.40
    for cost in costs:
        await _record(journal, cost)

    flags = [(await ledger.for_event(c.triggered_by_event_id))[0].over_budget for c in costs]
    assert flags == [False, False, True, True]
    alerts = await ledger.budget_alerts("2026-12")
    assert [(a.threshold_pct, a.spent_brl) for a in alerts] == [
        (80, Decimal("1.0500")),
        (100, Decimal("1.0500")),
    ]
    assert alerts[0].triggered_by_event_id == costs[2].triggered_by_event_id
    assert await ledger.budget_alerts("2026-11") == ()
    assert await ledger.spend_by_cost_center("2026-12") == {"CC-4120": Decimal("1.4000")}
    assert await ledger.spend_by_cost_center("2026-11") == {"CC-4120": Decimal("0.3500")}

    entries = await PostgresAuditLog(engine).read()
    assert verify_chain(entries)
    third: Any = entries[3].payload
    assert third["budget"]["over_budget_cost_event_ids"] == [str(costs[2].cost_event_id)]
    assert [a["threshold_pct"] for a in third["budget"]["alerts"]] == [80, 100]


async def test_concurrent_writers_raise_each_alert_once(engine: AsyncEngine) -> None:
    journal, ledger = PostgresDecisionJournal(engine), PostgresCostLedger(engine)
    costs = [_cost("0.1000") for _ in range(20)]  # 2.00 in total, budget 1.00
    await asyncio.gather(*(_record(journal, c) for c in costs))
    alerts = await ledger.budget_alerts()
    assert sorted(a.threshold_pct for a in alerts) == [80, 100]
    assert {a.spent_brl for a in alerts} == {Decimal("0.8000"), Decimal("1.0000")}
    flagged = [(await ledger.for_event(c.triggered_by_event_id))[0] for c in costs]
    assert sum(c.over_budget for c in flagged) == 10  # exactly the events past R$ 1.00


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE budget_alert SET spent_brl = 0",
        "DELETE FROM budget_alert",
        "TRUNCATE budget_alert",
        "UPDATE cost_event SET over_budget = false",
        "UPDATE budget_spend SET spent_brl = 0",
        "DELETE FROM budget_spend",
    ],
)
async def test_budget_facts_are_append_only(engine: AsyncEngine, statement: str) -> None:
    journal = PostgresDecisionJournal(engine)
    await _record(journal, _cost("2.0000"))
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement))


async def _totals(engine: AsyncEngine) -> list[tuple[str, str, Decimal]]:
    async with engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT cost_center, period, spent_brl FROM budget_spend ORDER BY seq")
        )
        return [(r.cost_center, r.period, r.spent_brl) for r in rows]


async def test_each_write_appends_the_month_to_date_total(engine: AsyncEngine) -> None:
    journal = PostgresDecisionJournal(engine)
    for amount in ("0.3500", "0.3500", "0.0800"):
        await _record(journal, _cost(amount))
    await PostgresCostLedger(engine).append([_cost("0.1000")])  # standalone writes count too
    await _record(journal, _cost("0.0100", at=datetime(2026, 12, 1, 2, tzinfo=UTC)))
    assert await _totals(engine) == [
        ("CC-4120", "2026-12", Decimal("0.3500")),
        ("CC-4120", "2026-12", Decimal("0.7000")),
        ("CC-4120", "2026-12", Decimal("0.7800")),
        ("CC-4120", "2026-12", Decimal("0.8800")),
        ("CC-4120", "2026-11", Decimal("0.0100")),  # a new month starts its own total
    ]


async def test_spend_recorded_before_the_totals_existed_is_summed_once(
    engine: AsyncEngine,
) -> None:
    from orchestrator.adapters.postgres_store import _insert_costs

    async with engine.begin() as conn:  # as written before migration 0009: no total row
        await _insert_costs(conn, [_cost("0.9000")])
    second = _cost("0.2000")
    await _record(PostgresDecisionJournal(engine), second)
    assert await _totals(engine) == [("CC-4120", "2026-12", Decimal("1.1000"))]
    ledger = PostgresCostLedger(engine)
    assert (await ledger.for_event(second.triggered_by_event_id))[0].over_budget is True
    assert [a.threshold_pct for a in await ledger.budget_alerts()] == [80, 100]


async def test_running_total_matches_the_ledger_after_concurrent_writes(
    engine: AsyncEngine,
) -> None:
    journal = PostgresDecisionJournal(engine)
    await asyncio.gather(*(_record(journal, _cost("0.0700")) for _ in range(15)))
    *_, (_, _, latest) = await _totals(engine)
    assert latest == Decimal("1.0500")
    ledger = PostgresCostLedger(engine)
    assert await ledger.spend_by_cost_center("2026-12") == {"CC-4120": latest}
