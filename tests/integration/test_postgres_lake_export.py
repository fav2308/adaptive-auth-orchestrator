"""Lake export from real Postgres (ADR-0014)."""

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresChallengeStore,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.application.lake_export import LakeExporter
from orchestrator.infra.lake import ParquetLakeSink, open_lake
from orchestrator.ports.lake import (
    AUDIT_EVENTS,
    COST_EVENTS,
    DECISIONS,
    FACTOR_ATTEMPTS,
    PROVIDER_CALLS,
    REVIEW_VERDICTS,
)
from tests.lake_helpers import history, runtime_with

pytestmark = pytest.mark.integration


async def test_export_from_postgres(engine: AsyncEngine, tmp_path: Path) -> None:
    stores = (
        PostgresAuditLog(engine),
        PostgresCostLedger(engine),
        PostgresDecisionJournal(engine),
        PostgresChallengeStore(engine),
    )
    runtime = runtime_with(stores)
    await history(runtime, decisions=2)

    def exporter(batch: int) -> LakeExporter:
        return LakeExporter(
            audit=PostgresAuditLog(engine),
            costs=PostgresCostLedger(engine),
            sink=ParquetLakeSink(tmp_path),
            batch_size=batch,
        )

    result = await exporter(2).export()
    assert result.rows == {
        DECISIONS: 3,
        COST_EVENTS: 7,
        FACTOR_ATTEMPTS: 2,
        REVIEW_VERDICTS: 0,
        PROVIDER_CALLS: 8,
        AUDIT_EVENTS: 5,
    }

    await history(runtime, decisions=0)
    second = await exporter(100).export()
    assert (second.before, second.after) == (5, 8)

    lake = open_lake(tmp_path)
    async with engine.connect() as conn:
        db_total = (await conn.execute(text("SELECT sum(cost_brl) FROM cost_event"))).scalar_one()
        db_count = (await conn.execute(text("SELECT count(*) FROM audit_event"))).scalar_one()
    assert lake.execute("SELECT sum(cost_brl) FROM cost_events").fetchone() == (db_total,)
    assert lake.execute("SELECT count(*) FROM audit_events").fetchone() == (db_count,)
    assert lake.execute("SELECT count(*) FROM cost_events").fetchone() == (10,)


async def test_by_ids_reads_in_bounded_chunks(engine: AsyncEngine) -> None:
    import orchestrator.adapters.postgres_store as store

    runtime = runtime_with(
        (
            PostgresAuditLog(engine),
            PostgresCostLedger(engine),
            PostgresDecisionJournal(engine),
            PostgresChallengeStore(engine),
        )
    )
    await history(runtime, decisions=2)
    async with engine.connect() as conn:
        ids = [r[0] for r in await conn.execute(text("SELECT cost_event_id FROM cost_event"))]
    original = store._IDS_PER_QUERY
    store._IDS_PER_QUERY = 2
    try:
        found = await PostgresCostLedger(engine).by_ids([*ids, *ids])
    finally:
        store._IDS_PER_QUERY = original
    assert sorted(e.cost_event_id for e in found) == sorted(ids)
    assert await PostgresCostLedger(engine).by_ids([]) == ()
