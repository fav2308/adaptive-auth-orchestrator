import asyncio
from datetime import timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory
from orchestrator.infra.db import metadata
from tests.factories import EVENT_ID, FIXED_NOW, make_context

pytestmark = pytest.mark.integration


def _cost(cost_id: UUID | None = None, event_id: UUID = EVENT_ID) -> CostEvent:
    return CostEvent(
        cost_event_id=cost_id or uuid4(),
        context=make_context(),
        category=CostCategory.ENRICHMENT,
        item="bureau_check",
        provider="bureau-sim",
        unit_cost_brl=Decimal("0.3500"),
        cost_brl=Decimal("0.3500"),
        price_version="synthetic-2026-12",
        triggered_by_event_id=event_id,
        timestamp=FIXED_NOW,
    )


async def _record(journal: PostgresDecisionJournal, *costs: CostEvent, **payload: object) -> None:
    await journal.record(
        cost_events=costs,
        audit_id=uuid4(),
        audit_type="decision",
        event_id=EVENT_ID,
        payload={"outcome": "allow", "confidence": 1.0, **payload},  # type: ignore[dict-item]
        timestamp=FIXED_NOW.astimezone(timezone(timedelta(hours=-3))),
    )


#: Alembic cannot compare expression indexes; migration 0017 is checked on its own.
EXPRESSION_INDEXES = {"ix_audit_event_subject"}


def _comparable(obj: object, name: str | None, type_: str, reflected: bool, other: object) -> bool:
    return not (type_ == "index" and name in EXPRESSION_INDEXES)


async def test_migration_matches_schema(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        diff = await conn.run_sync(
            lambda sync: compare_metadata(
                MigrationContext.configure(sync, opts={"include_object": _comparable}), metadata
            )
        )
    assert diff == []


async def test_journal_records_costs_and_chained_audit(engine: AsyncEngine) -> None:
    journal = PostgresDecisionJournal(engine)
    await _record(journal, _cost(), _cost())
    await _record(journal, nested={"b": [1, 2], "a": None})
    audit = await PostgresAuditLog(engine).read()
    assert [e.sequence for e in audit] == [1, 2]
    assert verify_chain(audit)
    costs = await PostgresCostLedger(engine).for_event(EVENT_ID)
    assert len(costs) == 2
    assert costs[0].unit_cost_brl == Decimal("0.3500")
    assert costs[0].context.cost_center == "CC-4120"


async def test_journal_is_atomic(engine: AsyncEngine) -> None:
    journal = PostgresDecisionJournal(engine)
    duplicate = uuid4()
    await _record(journal, _cost(duplicate))
    with pytest.raises(DuplicateEntryError):
        await _record(journal, _cost(), _cost(duplicate))
    assert await PostgresCostLedger(engine).count() == 1
    assert len(await PostgresAuditLog(engine).read()) == 1


async def test_concurrent_writers_keep_chain_valid(engine: AsyncEngine) -> None:
    journal = PostgresDecisionJournal(engine)
    await asyncio.gather(*(_record(journal, _cost(), i=i) for i in range(20)))
    entries = await PostgresAuditLog(engine).read()
    assert len(entries) == 20
    assert verify_chain(entries)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE {t} SET timestamp = now()",
        "DELETE FROM {t}",
        "TRUNCATE {t}",
    ],
)
@pytest.mark.parametrize("table", ["cost_event", "audit_event"])
async def test_database_enforces_append_only(
    engine: AsyncEngine, table: str, statement: str
) -> None:
    await _record(PostgresDecisionJournal(engine), _cost())
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement.format(t=table)))


async def test_standalone_audit_and_ledger_adapters(engine: AsyncEngine) -> None:
    audit = PostgresAuditLog(engine)
    audit_id = uuid4()
    entry = await audit.append(
        audit_id=audit_id, type="decision", event_id=EVENT_ID, payload={}, timestamp=FIXED_NOW
    )
    assert (await audit.for_event(EVENT_ID)) == (entry,)
    assert await audit.read(from_sequence=2) == ()
    with pytest.raises(DuplicateEntryError):
        await audit.append(
            audit_id=audit_id, type="decision", event_id=EVENT_ID, payload={}, timestamp=FIXED_NOW
        )

    ledger = PostgresCostLedger(engine)
    cost = _cost()
    await ledger.append([cost])
    await ledger.append([])
    assert await ledger.for_event(EVENT_ID) == (cost,)
    with pytest.raises(DuplicateEntryError):
        await ledger.append([cost])


async def test_recent_and_cost_summary(engine: AsyncEngine) -> None:
    journal = PostgresDecisionJournal(engine)
    await _record(journal, _cost(), _cost())
    await _record(journal, _cost(), n=2)
    audit = PostgresAuditLog(engine)
    await audit.append(
        audit_id=uuid4(), type="other", event_id=EVENT_ID, payload={}, timestamp=FIXED_NOW
    )
    recent = await audit.recent(limit=10, type="decision")
    assert [e.sequence for e in recent] == [2, 1]
    assert [e.sequence for e in await audit.recent(limit=1)] == [3]

    [row] = await PostgresCostLedger(engine).summary()
    assert (row.cost_center, row.item, row.events) == ("CC-4120", "bureau_check", 3)
    assert row.total_brl == Decimal("1.0500")
