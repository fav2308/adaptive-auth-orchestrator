"""Materialize ``features-v1`` from the lake with DuckDB (ADR-0015).

The source is every event table of the lake that exists: the SYNTHETIC history
(``auth_events``) and the decisions exported from the orchestrator (``decisions``). Only
behavioral columns are read; ground-truth ``label_*`` columns never feed a feature.
"""

from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any

import duckdb

from orchestrator.domain.features import (
    FEATURE_SET_VERSION,
    LOOKBACK,
    DeviceFeatures,
    FeatureSnapshot,
    SubjectFeatures,
)

#: Lake tables that hold events, with the columns features may read.
EVENT_SOURCES: tuple[str, ...] = ("auth_events", "decisions")
_EVENT_COLUMNS = "subject_id, device_id, use_case, value_brl, occurred_at"

_SUBJECTS = """
WITH ev AS ({events}),
first_use AS (
    SELECT subject_id, device_id, min(occurred_at) AS first_at FROM ev GROUP BY 1, 2
),
new_devices AS (
    SELECT subject_id, count(*) AS n FROM first_use WHERE first_at >= $t7d GROUP BY 1
)
SELECT
    ev.subject_id,
    count(*) FILTER (WHERE occurred_at >= $t1d) AS events_24h,
    count(*) FILTER (WHERE occurred_at >= $t7d) AS events_7d,
    count(*) FILTER (WHERE occurred_at >= $t30d) AS events_30d,
    count(DISTINCT device_id) FILTER (WHERE occurred_at >= $t30d) AS distinct_devices_30d,
    coalesce(any_value(new_devices.n), 0) AS new_devices_7d,
    count(*) FILTER (WHERE use_case = 'pix' AND occurred_at >= $t1d) AS pix_count_24h,
    coalesce(sum(value_brl) FILTER (WHERE use_case = 'pix' AND occurred_at >= $t1d), 0)
        AS pix_total_24h_brl,
    count(*) FILTER (WHERE use_case = 'pix') AS pix_count_90d,
    quantile_disc(value_brl, 0.95) FILTER (WHERE use_case = 'pix') AS pix_p95_90d_brl,
    count(*) FILTER (WHERE use_case = 'profile_change' AND occurred_at >= $t7d)
        AS profile_changes_7d,
    count(*) FILTER (WHERE use_case = 'credit_request' AND occurred_at >= $t7d)
        AS credit_requests_7d,
    max(occurred_at) AS last_event_at
FROM ev LEFT JOIN new_devices USING (subject_id)
GROUP BY ev.subject_id
ORDER BY ev.subject_id
"""

_DEVICES = """
WITH ev AS ({events})
SELECT
    device_id,
    count(*) FILTER (WHERE occurred_at >= $t1d) AS events_24h,
    count(DISTINCT subject_id) FILTER (WHERE occurred_at >= $t30d) AS distinct_subjects_30d,
    count(*) FILTER (WHERE use_case = 'credit_request' AND occurred_at >= $t7d)
        AS credit_requests_7d,
    min(occurred_at) AS first_seen_at
FROM ev
GROUP BY device_id
ORDER BY device_id
"""


def _tables(connection: duckdb.DuckDBPyConnection) -> list[str]:
    rows = connection.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
    ).fetchall()
    names = {row[0] for row in rows}
    return [t for t in EVENT_SOURCES if t in names]


def events_query(connection: duckdb.DuckDBPyConnection) -> str:
    """SQL for the events inside the lookback window, from every event table present."""
    tables = _tables(connection)
    if not tables:
        msg = f"the lake has no event table ({', '.join(EVENT_SOURCES)})"
        raise FileNotFoundError(msg)
    parts = [
        f"SELECT {_EVENT_COLUMNS} FROM {t} "  # noqa: S608 - constant names only
        "WHERE occurred_at >= $start AND occurred_at < $as_of"
        for t in tables
    ]
    return " UNION ALL ".join(parts)


def _records(
    connection: duckdb.DuckDBPyConnection, sql: str, params: dict[str, Any]
) -> list[dict[str, Any]]:
    cursor = connection.execute(sql, params)
    names = [column[0] for column in cursor.description or ()]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _only(events: str, column: str) -> str:
    return f"SELECT * FROM ({events}) WHERE {column} IN (SELECT unnest($ids))"  # noqa: S608


def compute_snapshot(
    connection: duckdb.DuckDBPyConnection,
    as_of: datetime,
    *,
    subject_ids: Collection[str] | None = None,
    device_ids: Collection[str] | None = None,
) -> FeatureSnapshot:
    """Features of every subject and device with events in ``[as_of - 90 days, as_of)``.

    With ``subject_ids`` / ``device_ids``, only those are computed (same values: a subject's
    features depend on its own events only, and likewise for a device). The backtest uses this.
    """
    events = events_query(connection)
    params: dict[str, Any] = {
        "as_of": as_of,
        "start": as_of - LOOKBACK,
        "t1d": as_of - timedelta(days=1),
        "t7d": as_of - timedelta(days=7),
        "t30d": as_of - timedelta(days=30),
    }
    subjects = tuple(
        SubjectFeatures(as_of=as_of, **row)
        for row in _select(connection, _SUBJECTS, events, "subject_id", subject_ids, params)
    )
    devices = tuple(
        DeviceFeatures(as_of=as_of, **row)
        for row in _select(connection, _DEVICES, events, "device_id", device_ids, params)
    )
    return FeatureSnapshot(
        feature_set_version=FEATURE_SET_VERSION, as_of=as_of, subjects=subjects, devices=devices
    )


def _select(
    connection: duckdb.DuckDBPyConnection,
    sql: str,
    events: str,
    column: str,
    ids: Collection[str] | None,
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    if ids is None:
        return _records(connection, sql.format(events=events), params)
    if not ids:
        return []
    return _records(
        connection, sql.format(events=_only(events, column)), {**params, "ids": sorted(ids)}
    )
