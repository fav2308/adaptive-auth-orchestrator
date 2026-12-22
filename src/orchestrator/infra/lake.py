"""Local lake: Parquet files partitioned by day, read with DuckDB (ADR-0001, 0013, 0014).

Layout of a lake directory::

    <lake>/_manifest.json                     SYNTHETIC history: what generated it
    <lake>/auth_events/dt=YYYY-MM-DD/part-0.parquet
    <lake>/_export_state.json                 export from Postgres: last committed audit entry
    <lake>/audit_events/dt=…/part-<first>-<last>-<i>.parquet
    <lake>/decisions/…  cost_events/…  factor_attempts/…

``dt`` is the UTC date of each table's time column. Money is ``DECIMAL(12,4)`` in Parquet and
DuckDB, like ``NUMERIC(12,4)`` in Postgres, so it never passes through float.
"""

import contextlib
import fcntl
import json
import os
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.dataset as ds

from orchestrator.adapters.lake_generator import COLUMNS, LakeBatch
from orchestrator.ports.lake import (
    AUDIT_EVENTS,
    COST_EVENTS,
    DECISIONS,
    EXPORT_TABLES,
    FACTOR_ATTEMPTS,
    PROVIDER_CALLS,
    REVIEW_VERDICTS,
    ExportChunk,
    ExportCursor,
)

MANIFEST = "_manifest.json"
EXPORT_STATE = "_export_state.json"
LOCK_FILE = "_export.lock"
AUTH_EVENTS = "auth_events"

_MONEY = pa.decimal128(12, 4)
_TIME = pa.timestamp("us", tz="UTC")
_DT = pa.field("dt", pa.string(), nullable=False)

AUTH_EVENTS_SCHEMA = pa.schema(
    [
        pa.field("event_id", pa.string(), nullable=False),
        pa.field("occurred_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("subject_id", pa.string(), nullable=False),
        pa.field("device_id", pa.string(), nullable=False),
        pa.field("consumer_id", pa.string(), nullable=False),
        pa.field("cost_center", pa.string(), nullable=False),
        pa.field("business_unit", pa.string(), nullable=False),
        pa.field("use_case", pa.string(), nullable=False),
        pa.field("channel", pa.string(), nullable=False),
        pa.field("value_brl", pa.decimal128(12, 4)),
        pa.field("device_trust_score", pa.float64()),
        pa.field("device_is_emulator", pa.bool_()),
        pa.field("device_is_rooted", pa.bool_()),
        pa.field("device_age_days", pa.int32()),
        pa.field("device_location_mismatch", pa.bool_()),
        pa.field("bureau_kyc_status", pa.string()),
        pa.field("bureau_fraud_flags", pa.int16()),
        pa.field("bureau_account_age_days", pa.int32()),
        pa.field("network_id", pa.string()),
        pa.field("geo_lat", pa.float64()),
        pa.field("geo_lon", pa.float64()),
        # What the carrier would answer about the SIM (ADR-0026); only read when a policy asks.
        pa.field("sim_days_since_change", pa.int32()),
        pa.field("sim_check_up", pa.bool_()),
        # Whether the subject has a face enrolled (ADR-0032); older lakes read as enrolled.
        pa.field("face_enrolled", pa.bool_()),
        pa.field("label_is_fraud", pa.bool_(), nullable=False),
        pa.field("label_scenario", pa.string(), nullable=False),
        pa.field("label_attack_id", pa.string()),
        _DT,
    ]
)

_SIGNALS = [
    pa.field("device_trust_score", pa.float64()),
    pa.field("device_is_emulator", pa.bool_()),
    pa.field("device_is_rooted", pa.bool_()),
    pa.field("device_age_days", pa.int32()),
    pa.field("device_location_mismatch", pa.bool_()),
    pa.field("bureau_kyc_status", pa.string()),
    pa.field("bureau_fraud_flags", pa.int16()),
    pa.field("bureau_account_age_days", pa.int32()),
    pa.field("network_id", pa.string()),
    pa.field("geo_lat", pa.float64()),
    pa.field("geo_lon", pa.float64()),
]
_CONTEXT = [
    pa.field("consumer_id", pa.string(), nullable=False),
    pa.field("cost_center", pa.string(), nullable=False),
    pa.field("business_unit", pa.string(), nullable=False),
    pa.field("use_case", pa.string(), nullable=False),
]

#: Schema of each exported table and the column its ``dt`` partition comes from.
EXPORT_SCHEMAS: dict[str, tuple[pa.Schema, str]] = {
    AUDIT_EVENTS: (
        pa.schema(
            [
                pa.field("sequence", pa.int64(), nullable=False),
                pa.field("audit_id", pa.string(), nullable=False),
                pa.field("type", pa.string(), nullable=False),
                pa.field("event_id", pa.string(), nullable=False),
                pa.field("recorded_at", _TIME, nullable=False),
                pa.field("hash_prev", pa.string(), nullable=False),
                pa.field("hash", pa.string(), nullable=False),
                pa.field("payload", pa.string(), nullable=False),
            ]
        ),
        "recorded_at",
    ),
    DECISIONS: (
        pa.schema(
            [
                pa.field("audit_sequence", pa.int64(), nullable=False),
                pa.field("event_id", pa.string(), nullable=False),
                pa.field("occurred_at", _TIME, nullable=False),
                pa.field("decided_at", _TIME, nullable=False),
                pa.field("subject_id", pa.string(), nullable=False),
                pa.field("device_id", pa.string(), nullable=False),
                *_CONTEXT,
                pa.field("channel", pa.string(), nullable=False),
                pa.field("value_brl", _MONEY),
                *_SIGNALS,
                pa.field("confidence", pa.float64(), nullable=False),
                pa.field("degraded", pa.bool_(), nullable=False),
                pa.field("score", pa.int32(), nullable=False),
                pa.field("scorer_version", pa.string(), nullable=False),
                pa.field("risk_reason_codes", pa.list_(pa.string()), nullable=False),
                pa.field("outcome", pa.string(), nullable=False),
                pa.field("required_assurance", pa.string(), nullable=False),
                pa.field("selected_factor", pa.string()),
                pa.field("policy_version", pa.string(), nullable=False),
                pa.field("decision_reason_codes", pa.list_(pa.string()), nullable=False),
                pa.field("shadow_policy_version", pa.string()),
                pa.field("shadow_outcome", pa.string()),
                pa.field("shadow_diverges", pa.bool_()),
                # Full shadow path (ADR-0029); older files read as null.
                pa.field("shadow_required_assurance", pa.string()),
                pa.field("shadow_selected_factor", pa.string()),
                pa.field("shadow_reason_codes", pa.list_(pa.string())),
                pa.field("shadow_divergence_kind", pa.string()),
                pa.field("shadow_error", pa.string()),
                pa.field("shadow_estimated_factor_cost_brl", _MONEY),
                pa.field("shadow_sim_check_status", pa.string()),
                pa.field("shadow_pix_limit_reason", pa.string()),
                pa.field("shadow_scorer_version", pa.string()),
                pa.field("shadow_features_available", pa.bool_()),
                pa.field("shadow_score", pa.int32()),
                pa.field("shadow_score_reason_codes", pa.list_(pa.string())),
                pa.field("shadow_score_outcome", pa.string()),
                pa.field("shadow_score_required_assurance", pa.string()),
                pa.field("shadow_score_diverges", pa.bool_()),
                pa.field("sim_check_status", pa.string()),
                pa.field("sim_days_since_change", pa.int32()),
                # Face enrollment lookup (ADR-0027/0031); NULL when none ran or in older files.
                pa.field("face_enrolled", pa.bool_()),
                pa.field("face_bureau_checked_at", _TIME),
                pa.field("challenge_id", pa.string()),
                pa.field("consumer_version", pa.int32()),
                pa.field("latency_ms", pa.int32()),
                pa.field("enrichment_cost_brl", _MONEY),
                pa.field("estimated_factor_cost_brl", _MONEY),
                # Demo scenario of the app signals (ADR-0052); NULL for real events and in
                # older files. Never learned from (features, backtest, agents).
                pa.field("app_scenario", pa.string()),
            ]
        ),
        "decided_at",
    ),
    COST_EVENTS: (
        pa.schema(
            [
                pa.field("audit_sequence", pa.int64(), nullable=False),
                pa.field("cost_event_id", pa.string(), nullable=False),
                *_CONTEXT,
                pa.field("category", pa.string(), nullable=False),
                pa.field("item", pa.string(), nullable=False),
                pa.field("provider", pa.string(), nullable=False),
                pa.field("quantity", pa.int32(), nullable=False),
                pa.field("unit_cost_brl", _MONEY, nullable=False),
                pa.field("cost_brl", _MONEY, nullable=False),
                pa.field("price_version", pa.string(), nullable=False),
                pa.field("triggered_by_event_id", pa.string(), nullable=False),
                pa.field("occurred_at", _TIME, nullable=False),
                pa.field("over_budget", pa.bool_(), nullable=False),
            ]
        ),
        "occurred_at",
    ),
    FACTOR_ATTEMPTS: (
        pa.schema(
            [
                pa.field("audit_sequence", pa.int64(), nullable=False),
                pa.field("event_id", pa.string(), nullable=False),
                pa.field("challenge_id", pa.string(), nullable=False),
                pa.field("seq", pa.int32(), nullable=False),
                pa.field("kind", pa.string(), nullable=False),
                pa.field("factor", pa.string(), nullable=False),
                pa.field("result", pa.string(), nullable=False),
                pa.field("occurred_at", _TIME, nullable=False),
                pa.field("provider_reference", pa.string()),
                # Provider call behind the attempt (ADR-0030); null on fallbacks, older files.
                pa.field("provider", pa.string()),
                pa.field("provider_status", pa.string()),
                pa.field("latency_ms", pa.int32()),
            ]
        ),
        "occurred_at",
    ),
    PROVIDER_CALLS: (
        pa.schema(
            [
                pa.field("audit_sequence", pa.int64(), nullable=False),
                pa.field("event_id", pa.string(), nullable=False),
                pa.field("called_at", _TIME, nullable=False),
                # decision (active policy), shadow (a lookup only the shadow made) or challenge.
                pa.field("source", pa.string(), nullable=False),
                # lookup, dispatch or verify.
                pa.field("operation", pa.string(), nullable=False),
                pa.field("provider", pa.string(), nullable=False),
                # The SLA service (ADR-0030): device_lookup, otp_sms, face_biometrics, ...
                pa.field("service", pa.string(), nullable=False),
                pa.field("status", pa.string(), nullable=False),
                pa.field("latency_ms", pa.int32(), nullable=False),
                # Who triggered the call; null for challenges recorded before ADR-0030.
                pa.field("consumer_id", pa.string()),
                pa.field("cost_center", pa.string()),
                pa.field("business_unit", pa.string()),
                pa.field("use_case", pa.string()),
            ]
        ),
        "called_at",
    ),
    REVIEW_VERDICTS: (
        pa.schema(
            [
                pa.field("audit_sequence", pa.int64(), nullable=False),
                pa.field("event_id", pa.string(), nullable=False),
                pa.field("decision_audit_id", pa.string(), nullable=False),
                pa.field("consumer_id", pa.string(), nullable=False),
                pa.field("reviewer", pa.string(), nullable=False),
                pa.field("decided_at", _TIME, nullable=False),
                pa.field("agent_recommendation", pa.string()),
                # After the case's deadline (ADR-0034); older exports have no column.
                pa.field("late", pa.bool_()),
                # Ground truth: hidden from agents like every ``label_*`` column.
                pa.field("label_verdict", pa.string(), nullable=False),
            ]
        ),
        "decided_at",
    ),
}
#: Every table a lake directory may hold.
LAKE_TABLES: tuple[str, ...] = (AUTH_EVENTS, *EXPORT_TABLES)
_EXPORT_FILE = re.compile(r"^part-(\d{12})-(\d{12})-\d+\.parquet$")


class LakeExistsError(Exception):
    """The target directory already holds data."""


class LakeBusyError(Exception):
    """Another export into the same lake directory is running."""


def _partitioning() -> ds.Partitioning:
    return ds.partitioning(pa.schema([_DT]), flavor="hive")


def write_lake(batch: LakeBatch, root: Path, *, overwrite: bool = False) -> Path:
    """Write a generated batch as a lake directory and return the ``auth_events`` path.

    An existing lake is replaced only with ``overwrite`` and only if it has a manifest, so a
    wrong path never deletes a directory this tool did not create.
    """
    target = root / AUTH_EVENTS
    if target.exists() or (root / MANIFEST).exists():
        if not overwrite:
            msg = f"{root} already holds a lake; use --overwrite to replace it"
            raise LakeExistsError(msg)
        if not (root / MANIFEST).is_file():
            msg = f"{root} has no {MANIFEST}: refusing to delete a directory not made by this tool"
            raise LakeExistsError(msg)
        shutil.rmtree(target, ignore_errors=True)
        (root / MANIFEST).unlink()
    root.mkdir(parents=True, exist_ok=True)

    columns: dict[str, list[Any]] = {name: batch.columns[name] for name in COLUMNS}
    columns["dt"] = [at.date().isoformat() for at in batch.columns["occurred_at"]]
    table = pa.Table.from_pydict(columns, schema=AUTH_EVENTS_SCHEMA)
    ds.write_dataset(
        table,
        target,
        format="parquet",
        partitioning=_partitioning(),
        basename_template="part-{i}.parquet",
        max_rows_per_group=128_000,
    )
    manifest = json.dumps(batch.manifest(), indent=2, sort_keys=True)
    (root / MANIFEST).write_text(manifest + "\n", encoding="utf-8")
    return target


def read_manifest(root: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    return data


def lake_tables(root: Path) -> tuple[str, ...]:
    """Tables of the lake that hold at least one Parquet file."""
    return tuple(t for t in LAKE_TABLES if any((root / t).glob("**/*.parquet")))


def open_lake(root: Path) -> duckdb.DuckDBPyConnection:
    """An in-memory DuckDB connection with one view per lake table that has data."""
    tables = lake_tables(root)
    if not tables:
        msg = f"no lake at {root} (no Parquet files under {', '.join(LAKE_TABLES)})"
        raise FileNotFoundError(msg)
    connection = duckdb.connect()
    connection.execute("SET TimeZone = 'UTC'")
    for table in tables:
        pattern = str(root / table / "**" / "*.parquet").replace("'", "''")
        connection.execute(
            f"CREATE VIEW {table} AS "  # noqa: S608 - constant table name, escaped local path
            f"SELECT * FROM read_parquet('{pattern}', hive_partitioning = true, "
            "union_by_name = true)"
        )
    return connection


@contextlib.contextmanager
def export_lock(root: Path) -> Iterator[None]:
    """Hold an exclusive lock on the lake directory; released when the process ends."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / LOCK_FILE).open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            msg = f"another export into {root} is running"
            raise LakeBusyError(msg) from exc
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class ParquetLakeSink:
    """Writes export chunks as Parquet; the cursor file is the commit (written last)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def cursor(self) -> ExportCursor | None:
        path = self.root / EXPORT_STATE
        if not path.is_file():
            return None
        state = json.loads(path.read_text(encoding="utf-8"))
        return ExportCursor(sequence=int(state["audit_sequence"]), hash=str(state["audit_hash"]))

    def discard_uncommitted(self) -> int:
        cursor = self.cursor()
        committed = cursor.sequence if cursor else 0
        removed = 0
        for table in EXPORT_TABLES:
            for path in sorted((self.root / table).glob("dt=*/part-*.parquet")):
                match = _EXPORT_FILE.match(path.name)
                if match and int(match.group(1)) > committed:
                    path.unlink()
                    removed += 1
                    with contextlib.suppress(OSError):
                        path.parent.rmdir()  # only if now empty
        return removed

    def write(self, chunk: ExportChunk) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        basename = f"part-{chunk.first_sequence:012d}-{chunk.last_sequence:012d}-{{i}}.parquet"
        for table in EXPORT_TABLES:
            rows = chunk.tables.get(table, ())
            if not rows:
                continue
            schema, time_column = EXPORT_SCHEMAS[table]
            data = pa.Table.from_pylist([dict(r) for r in rows], schema=schema)
            dt = [row[time_column].date().isoformat() for row in rows]
            data = data.append_column(_DT, pa.array(dt, pa.string()))
            ds.write_dataset(
                data,
                self.root / table,
                format="parquet",
                partitioning=_partitioning(),
                basename_template=basename,
                existing_data_behavior="overwrite_or_ignore",
            )
        state = {"audit_sequence": chunk.last_sequence, "audit_hash": chunk.last_hash}
        temporary = self.root / f"{EXPORT_STATE}.tmp"
        temporary.write_text(json.dumps(state, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temporary, self.root / EXPORT_STATE)
