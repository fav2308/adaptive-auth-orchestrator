"""Showback query against real Postgres: same lines as the in-memory ledger."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.postgres_store import PostgresCostLedger, PostgresDecisionJournal
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory, UseCase
from tests.factories import make_context

pytestmark = pytest.mark.integration


def _cost(
    amount: str,
    at: datetime,
    *,
    consumer: str = "cards-app",
    cc: str = "CC-4120",
    item: str = "bureau_check",
    version: str = "synthetic-2026-12",
) -> CostEvent:
    return CostEvent(
        cost_event_id=uuid4(),
        context=make_context(consumer_id=consumer, cost_center=cc, use_case=UseCase.LOGIN),
        category=CostCategory.ENRICHMENT,
        item=item,
        provider="bureau-sim",
        unit_cost_brl=Decimal(amount),
        cost_brl=Decimal(amount),
        price_version=version,
        triggered_by_event_id=uuid4(),
        timestamp=at,
    )


async def test_showback_matches_memory_ledger(engine: AsyncEngine) -> None:
    dec = datetime(2026, 12, 10, tzinfo=UTC)
    events = [
        _cost("0.3500", dec),
        _cost("0.3500", dec),
        _cost("0.4000", dec, version="synthetic-2026-12-b"),
        _cost("0.0800", dec, item="device_fingerprint"),
        _cost("0.3500", dec, consumer="cards-web"),
        _cost("0.9000", dec, consumer="pix-app", cc="CC-3300"),
        _cost("5.0000", datetime(2026, 12, 1, 2, 30, tzinfo=UTC)),  # 23:30 BRT on 30/11
    ]
    journal = PostgresDecisionJournal(engine)
    memory = InMemoryCostLedger()
    budgets = {"CC-4120": Decimal("1.0000"), "CC-3300": None}
    for event in events:
        await journal.record(
            cost_events=(event,),
            audit_id=uuid4(),
            audit_type="decision",
            event_id=event.triggered_by_event_id,
            payload={},
            timestamp=event.timestamp,
            budgets=budgets,
        )
    stored = PostgresCostLedger(engine)
    for event in events:
        await memory.append(await stored.for_event(event.triggered_by_event_id))

    lines = await stored.showback("CC-4120", "2026-12")
    assert lines == await memory.showback("CC-4120", "2026-12")
    assert [(ln.consumer_id, ln.item, ln.price_version, ln.events) for ln in lines] == [
        ("cards-app", "bureau_check", "synthetic-2026-12", 2),
        ("cards-app", "bureau_check", "synthetic-2026-12-b", 1),
        ("cards-app", "device_fingerprint", "synthetic-2026-12", 1),
        ("cards-web", "bureau_check", "synthetic-2026-12", 1),
    ]
    assert sum(ln.over_budget_brl for ln in lines) > 0  # spend passed R$ 1.00 in December
    november = await stored.showback("CC-4120", "2026-11")
    assert [(ln.events, ln.total_brl) for ln in november] == [(1, Decimal("5.0000"))]
    assert await stored.showback("CC-4120", "2027-01") == ()
