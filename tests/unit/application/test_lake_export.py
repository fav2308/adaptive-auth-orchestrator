from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.application.lake_export import LakeDivergedError, LakeExporter
from orchestrator.bootstrap import Stores
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.cost import CostEvent
from orchestrator.infra.lake import (
    EXPORT_STATE,
    LakeBusyError,
    ParquetLakeSink,
    export_lock,
    lake_tables,
    open_lake,
)
from orchestrator.ports.lake import (
    AUDIT_EVENTS,
    COST_EVENTS,
    DECISIONS,
    FACTOR_ATTEMPTS,
    PROVIDER_CALLS,
    REVIEW_VERDICTS,
)
from tests.lake_helpers import history, runtime_with


def _stores() -> tuple[Stores, InMemoryAuditLog, InMemoryCostLedger]:
    audit, costs, challenges = InMemoryAuditLog(), InMemoryCostLedger(), InMemoryChallengeStore()
    journal = InMemoryDecisionJournal(audit, costs, challenges)
    return (audit, costs, journal, challenges), audit, costs


def _exporter(
    audit: InMemoryAuditLog, costs: InMemoryCostLedger, root: Path, batch: int = 10_000
) -> LakeExporter:
    return LakeExporter(audit=audit, costs=costs, sink=ParquetLakeSink(root), batch_size=batch)


async def test_full_export(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    await history(runtime_with(stores), decisions=2)
    result = await _exporter(audit, costs, tmp_path).export()

    entries = await audit.read()
    assert (result.before, result.after) == (None, len(entries))
    assert result.rows == {
        DECISIONS: 3,
        COST_EVENTS: 7,
        FACTOR_ATTEMPTS: 2,
        REVIEW_VERDICTS: 0,
        PROVIDER_CALLS: 8,  # device and bureau of 3 decisions, an OTP dispatch and its verify
        AUDIT_EVENTS: 5,
    }
    assert set(lake_tables(tmp_path)) == {
        DECISIONS,
        COST_EVENTS,
        FACTOR_ATTEMPTS,
        PROVIDER_CALLS,
        AUDIT_EVENTS,
    }

    lake = open_lake(tmp_path)
    assert lake.execute("SELECT max(sequence) FROM audit_events").fetchone() == (5,)
    step_up = lake.execute(
        "SELECT outcome, selected_factor, required_assurance, device_is_emulator, score, "
        "list_contains(risk_reason_codes, 'DEVICE_EMULATOR'), challenge_id IS NOT NULL, "
        "typeof(enrichment_cost_brl) FROM decisions WHERE device_id = 'dev-demo-emulator'"
    ).fetchone()
    assert step_up == (
        "step_up",
        "otp_whatsapp",
        "substantial",
        True,
        60,
        True,
        True,
        "DECIMAL(12,4)",
    )
    lake_total = lake.execute("SELECT sum(cost_brl) FROM cost_events").fetchone()
    ledger_total = sum((c.cost_brl for c in await costs.by_ids(_all_ids(entries))), Decimal(0))
    assert lake_total == (ledger_total,)
    attempts = lake.execute(
        "SELECT kind, result FROM factor_attempts ORDER BY audit_sequence, seq"
    ).fetchall()
    assert attempts == [("dispatch", "sent"), ("verify", "passed")]
    # Each cost row points at the audit entry that recorded it.
    orphans = lake.execute(
        "SELECT count(*) FROM cost_events c LEFT JOIN audit_events a "
        "ON a.sequence = c.audit_sequence WHERE a.sequence IS NULL"
    ).fetchone()
    assert orphans == (0,)


def _all_ids(entries: Sequence[AuditEntry]) -> list[UUID]:
    return [UUID(str(i)) for e in entries for i in e.payload.get("cost_event_ids") or []]  # type: ignore[union-attr]


async def test_incremental_and_idempotent(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    runtime = runtime_with(stores)
    await history(runtime, decisions=1)
    first = await _exporter(audit, costs, tmp_path).export()
    files = sorted(tmp_path.glob("**/*.parquet"))

    again = await _exporter(audit, costs, tmp_path).export()
    assert (again.before, again.after) == (first.after, first.after)
    assert sum(again.rows.values()) == 0
    assert sorted(tmp_path.glob("**/*.parquet")) == files

    await history(runtime, decisions=1)
    second = await _exporter(audit, costs, tmp_path).export()
    assert second.before == first.after
    assert second.rows[DECISIONS] == 2
    lake = open_lake(tmp_path)
    assert lake.execute(
        "SELECT count(*), count(DISTINCT sequence) FROM audit_events"
    ).fetchone() == (8, 8)
    assert lake.execute("SELECT count(*) FROM decisions").fetchone() == (4,)


async def test_small_batches_give_the_same_lake(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    await history(runtime_with(stores), decisions=3)
    one = await _exporter(audit, costs, tmp_path / "one").export()
    many = await _exporter(audit, costs, tmp_path / "many", batch=2).export()
    assert one.rows == many.rows
    names = {p.name for p in (tmp_path / "many" / AUDIT_EVENTS).glob("dt=*/*.parquet")}
    assert "part-000000000001-000000000002-0.parquet" in names
    query = "SELECT * FROM {} ORDER BY 1, 2"
    for table in (DECISIONS, COST_EVENTS, FACTOR_ATTEMPTS, AUDIT_EVENTS):
        a = open_lake(tmp_path / "one").execute(query.format(table)).fetchall()
        b = open_lake(tmp_path / "many").execute(query.format(table)).fetchall()
        assert a == b


async def test_uncommitted_files_are_discarded(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    await history(runtime_with(stores), decisions=1)
    await _exporter(audit, costs, tmp_path).export()
    # A crash after writing files of chunk 5..9 but before the commit leaves orphans.
    orphan_dir = next((tmp_path / DECISIONS).glob("dt=*"))
    orphan = orphan_dir / "part-000000000005-000000000009-0.parquet"
    orphan.write_bytes(next(orphan_dir.glob("part-*.parquet")).read_bytes())
    fresh_dir = tmp_path / COST_EVENTS / "dt=2030-01-01"
    fresh_dir.mkdir()
    (fresh_dir / "part-000000000005-000000000009-0.parquet").write_bytes(b"partial")

    result = await _exporter(audit, costs, tmp_path).export()
    assert result.discarded_files == 2
    assert not orphan.exists()
    assert not fresh_dir.exists()
    assert open_lake(tmp_path).execute("SELECT count(*) FROM decisions").fetchone() == (2,)


async def test_reset_database_is_detected(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    await history(runtime_with(stores), decisions=1)
    await _exporter(audit, costs, tmp_path).export()

    other_stores, other_audit, other_costs = _stores()
    await history(runtime_with(other_stores), decisions=3)
    with pytest.raises(LakeDivergedError, match="database reset"):
        await _exporter(other_audit, other_costs, tmp_path).export()
    empty_audit, empty_costs = InMemoryAuditLog(), InMemoryCostLedger()
    with pytest.raises(LakeDivergedError, match="database reset"):
        await _exporter(empty_audit, empty_costs, tmp_path).export()


class _TamperedAudit(InMemoryAuditLog):
    def __init__(self, source: InMemoryAuditLog) -> None:
        super().__init__()
        self.source = source

    async def read(self, from_sequence: int = 1, limit: int = 1000) -> tuple[AuditEntry, ...]:
        entries = await self.source.read(from_sequence, limit)
        return tuple(
            e.model_copy(update={"payload": {**e.payload, "consumer_version": 999}})
            if e.sequence == 2
            else e
            for e in entries
        )


async def test_tampered_chain_exports_nothing(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    await history(runtime_with(stores), decisions=1)
    with pytest.raises(LakeDivergedError, match="does not verify"):
        await _exporter(_TamperedAudit(audit), costs, tmp_path).export()
    assert not (tmp_path / EXPORT_STATE).exists()
    assert lake_tables(tmp_path) == ()


class _LosingLedger(InMemoryCostLedger):
    def __init__(self, source: InMemoryCostLedger) -> None:
        super().__init__()
        self.source = source

    async def by_ids(self, ids: Sequence[UUID]) -> tuple[CostEvent, ...]:
        return (await self.source.by_ids(ids))[1:]


async def test_missing_cost_events_stop_the_export(tmp_path: Path) -> None:
    stores, audit, costs = _stores()
    await history(runtime_with(stores), decisions=1)
    with pytest.raises(LakeDivergedError, match="1 cost events"):
        await _exporter(audit, _LosingLedger(costs), tmp_path).export()


def test_export_lock_is_exclusive(tmp_path: Path) -> None:
    with export_lock(tmp_path), pytest.raises(LakeBusyError), export_lock(tmp_path):
        pass  # pragma: no cover - never reached
    with export_lock(tmp_path):  # released after the first block
        pass
