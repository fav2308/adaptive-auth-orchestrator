# ADR-0014: Incremental lake export driven by the audit chain
**Status:** Accepted · **Date:** 2026-12-16

## Context
Backtests, behavioral features and the out-of-band agents (Phase 3) must read what the
orchestrator decided and spent without touching the transactional database. The facts are
append-only (ADR-0006), and every decision or challenge step is one audit entry that holds, or
references, everything else: the event, signals, score, decision, shadow result, attempts and the
ids of its cost events.

## Decision
1. **The audit `sequence` is the cursor.** Entries are written under the chain lock with
   `sequence = last + 1` (ADR-0006), so "everything after sequence N" is exact and has no gaps.
   `cost_event` has no such column; it is reached through the `cost_event_ids` of the entries.
2. **Only a verified chain is exported.** Each chunk is checked with `verify_segment` (hash of
   every entry, link to the previous one, contiguous sequences). Before exporting, the entry at
   the cursor must still exist with the same hash; otherwise the database was reset or changed
   and the export stops (`LakeDivergedError`) instead of mixing two histories. A referenced cost
   event that is missing also stops it.
3. **Tables** (Parquet, `dt` partitions, DuckDB views, money `DECIMAL(12,4)`):
   - `audit_events`: the entries, with `payload` as canonical JSON;
   - `decisions`: one flat row per decision, with the **same signal columns as the synthetic
     `auth_events`**, so backtests and features read both the same way;
   - `cost_events`: the ledger rows, each with the `audit_sequence` that recorded it;
   - `factor_attempts`: challenge attempts from the hashed payloads.
4. **Commit = cursor file.** A chunk's files are named `part-<first>-<last>-<i>.parquet`; after
   all of them are written, `_export_state.json` (sequence and hash) is replaced atomically. A run
   that crashed in between leaves files with `first > cursor`, which the next run deletes before it
   starts. Running the export twice writes nothing new.
5. **One exporter at a time** per lake directory (`flock` on `_export.lock`).
6. **Ports:** the exporter (`application/lake_export.py`) uses `AuditLog.read`, a new
   `CostLedger.by_ids` (bounded `IN` lists: asyncpg allows 32,767 parameters) and a `LakeSink`
   port implemented by `ParquetLakeSink`.
7. **CLI:** `lake export [--out --batch-size]` and `lake query "<SQL>"` (DuckDB, prints TSV).
   `lake query` is an operator tool on local files; agents will get their own read-only views
   without the `label_*` columns (step 7).

## Consequences
+ The lake is a verified copy of the audit chain: what an analysis reads is what was hashed.
+ Re-runnable and crash-safe without a database table for the cursor.
+ Decisions from production and synthetic history share their signal columns.
− Rows outside the audit chain (none today: every cost write goes through the journal) would not
  be exported. A new writer must reference its rows from an audit entry.
− Each run reads at most `batch_size` entries per round trip; a large first export takes a while
  (measured locally: 79 entries in well under a second).

## Alternatives
- Cursor on `cost_event.timestamp`: not monotonic in commit order (event time, concurrent
  writers), so rows could be skipped.
- Logical replication / CDC into the lake: the production target (ADR-0001: S3 + Iceberg), too
  heavy for the prototype.
- Re-export everything each time: simple but slow, and it hides divergence instead of detecting it.
