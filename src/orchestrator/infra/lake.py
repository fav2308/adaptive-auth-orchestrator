"""Local lake: Parquet files partitioned by day, read with DuckDB (ADR-0001, ADR-0013).

Layout of a lake directory::

    <lake>/_manifest.json                        what generated it (synthetic, config, counts)
    <lake>/auth_events/dt=YYYY-MM-DD/part-0.parquet

``dt`` is the UTC date of ``occurred_at``. Money is ``DECIMAL(12,4)`` in Parquet and DuckDB,
like ``NUMERIC(12,4)`` in Postgres, so it never passes through float.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.dataset as ds

from orchestrator.adapters.lake_generator import COLUMNS, LakeBatch

MANIFEST = "_manifest.json"
AUTH_EVENTS = "auth_events"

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
        pa.field("label_is_fraud", pa.bool_(), nullable=False),
        pa.field("label_scenario", pa.string(), nullable=False),
        pa.field("label_attack_id", pa.string()),
        pa.field("dt", pa.string(), nullable=False),
    ]
)


class LakeExistsError(Exception):
    """The target directory already holds data."""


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
        partitioning=ds.partitioning(pa.schema([pa.field("dt", pa.string())]), flavor="hive"),
        basename_template="part-{i}.parquet",
        max_rows_per_group=128_000,
    )
    manifest = json.dumps(batch.manifest(), indent=2, sort_keys=True)
    (root / MANIFEST).write_text(manifest + "\n", encoding="utf-8")
    return target


def read_manifest(root: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    return data


def open_lake(root: Path) -> duckdb.DuckDBPyConnection:
    """An in-memory DuckDB connection with one view per lake table (read-only on the files)."""
    if not (root / AUTH_EVENTS).is_dir():
        msg = f"no lake at {root} (missing {AUTH_EVENTS}/)"
        raise FileNotFoundError(msg)
    connection = duckdb.connect()
    pattern = str(root / AUTH_EVENTS / "**" / "*.parquet").replace("'", "''")
    connection.execute(
        f"CREATE VIEW {AUTH_EVENTS} AS "  # noqa: S608 - constant name, escaped local path
        f"SELECT * FROM read_parquet('{pattern}', hive_partitioning = true)"
    )
    return connection
