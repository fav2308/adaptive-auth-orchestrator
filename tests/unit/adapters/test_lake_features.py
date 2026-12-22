"""Features computed by DuckDB match a plain-Python reference on the same events."""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from orchestrator.adapters import lake_features
from orchestrator.adapters.lake_features import compute_snapshot
from orchestrator.adapters.lake_generator import COLUMNS, LakeBatch, LakeConfig, generate
from orchestrator.domain.features import FEATURE_SET_VERSION, MAX_CONTEXT_ITEMS, MIN_PLACE_EVENTS
from orchestrator.infra.lake import open_lake, write_lake

CONFIG = LakeConfig(
    seed=11, subjects=120, events=3000, days=40, end_date=date(2026, 12, 15), fraud_rate=0.03
)
#: Inside the window, so later events must be ignored (no look-ahead).
AS_OF = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)


@pytest.fixture(scope="module")
def batch() -> LakeBatch:
    return generate(CONFIG)


@pytest.fixture(scope="module")
def lake(batch: LakeBatch, tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("lake")
    write_lake(batch, root)
    return root


def _rows(batch: LakeBatch) -> list[dict[str, Any]]:
    return [{c: batch.columns[c][i] for c in COLUMNS} for i in range(batch.rows)]


def _p95(values: list[Decimal]) -> Decimal:
    """Nearest-rank percentile, as DuckDB's quantile_disc: index ceil(0.95 n) - 1."""
    ordered = sorted(values)
    return ordered[-(-len(ordered) * 95 // 100) - 1]


def _reference(rows: list[dict[str, Any]], as_of: datetime) -> dict[str, dict[str, Any]]:
    window = [r for r in rows if as_of - timedelta(days=90) <= r["occurred_at"] < as_of]
    t1, t7, t30 = (as_of - timedelta(days=d) for d in (1, 7, 30))
    first_use: dict[tuple[str, str], datetime] = {}
    by_subject: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in window:
        key = (r["subject_id"], r["device_id"])
        first_use[key] = min(first_use.get(key, r["occurred_at"]), r["occurred_at"])
        by_subject[r["subject_id"]].append(r)
    out = {}
    for sid, events in by_subject.items():
        pix = [e for e in events if e["use_case"] == "pix"]
        pix24 = [e for e in pix if e["occurred_at"] >= t1]
        out[sid] = {
            "events_24h": sum(e["occurred_at"] >= t1 for e in events),
            "events_7d": sum(e["occurred_at"] >= t7 for e in events),
            "events_30d": sum(e["occurred_at"] >= t30 for e in events),
            "distinct_devices_30d": len(
                {e["device_id"] for e in events if e["occurred_at"] >= t30}
            ),
            "new_devices_7d": sum(1 for (s, _), at in first_use.items() if s == sid and at >= t7),
            "pix_count_24h": len(pix24),
            "pix_total_24h_brl": sum((e["value_brl"] for e in pix24), Decimal(0)),
            "pix_count_90d": len(pix),
            "pix_p95_90d_brl": _p95([e["value_brl"] for e in pix]) if pix else None,
            "profile_changes_7d": sum(
                e["use_case"] == "profile_change" and e["occurred_at"] >= t7 for e in events
            ),
            "credit_requests_7d": sum(
                e["use_case"] == "credit_request" and e["occurred_at"] >= t7 for e in events
            ),
            "last_event_at": max(e["occurred_at"] for e in events),
            **_context(events),
        }
    return out


def _context(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Devices (most recently used first), networks and places (most frequent first)."""
    first: dict[str, datetime] = {}
    last: dict[str, datetime] = {}
    for e in events:
        device, at = e["device_id"], e["occurred_at"]
        first[device] = min(first.get(device, at), at)
        last[device] = max(last.get(device, at), at)
    devices = sorted(first, key=lambda d: (-last[d].timestamp(), d))[:MAX_CONTEXT_ITEMS]
    networks = Counter(e["network_id"] for e in events if e["network_id"] is not None)
    places = Counter((e["geo_lat"], e["geo_lon"]) for e in events if e["geo_lat"] is not None)
    habitual = [(p, n) for p, n in places.items() if n >= MIN_PLACE_EVENTS]
    return {
        "devices_first_seen": tuple({"device_id": d, "first_seen_at": first[d]} for d in devices),
        "networks_90d": tuple(
            sorted(networks, key=lambda n: (-networks[n], n))[:MAX_CONTEXT_ITEMS]
        ),
        "places_90d": tuple(
            {"lat": lat, "lon": lon}
            for (lat, lon), _ in sorted(habitual, key=lambda x: (-x[1], *x[0]))[:MAX_CONTEXT_ITEMS]
        ),
    }


def test_subject_features_match_the_reference(batch: LakeBatch, lake: Path) -> None:
    snapshot = compute_snapshot(open_lake(lake), AS_OF)
    expected = _reference(_rows(batch), AS_OF)
    assert snapshot.feature_set_version == FEATURE_SET_VERSION
    assert {s.subject_id for s in snapshot.subjects} == set(expected)
    for features in snapshot.subjects:
        got = features.model_dump(exclude={"subject_id", "feature_set_version", "as_of"})
        assert got == expected[features.subject_id], features.subject_id


def test_restricting_ids_gives_the_same_values(lake: Path) -> None:
    connection = open_lake(lake)
    full = compute_snapshot(connection, AS_OF)
    subjects = {s.subject_id for s in full.subjects[::7]} | {"subj-unknown"}
    devices = {d.device_id for d in full.devices[::5]}
    part = compute_snapshot(connection, AS_OF, subject_ids=subjects, device_ids=devices)
    assert part.subjects == tuple(s for s in full.subjects if s.subject_id in subjects)
    assert part.devices == tuple(d for d in full.devices if d.device_id in devices)
    empty = compute_snapshot(connection, AS_OF, subject_ids=(), device_ids=())
    assert empty.subjects == empty.devices == ()


def test_device_features_match_the_reference(batch: LakeBatch, lake: Path) -> None:
    snapshot = compute_snapshot(open_lake(lake), AS_OF)
    window = [r for r in _rows(batch) if AS_OF - timedelta(days=90) <= r["occurred_at"] < AS_OF]
    t1, t7, t30 = (AS_OF - timedelta(days=d) for d in (1, 7, 30))
    by_device: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in window:
        by_device[r["device_id"]].append(r)
    assert {d.device_id for d in snapshot.devices} == set(by_device)
    for features in snapshot.devices:
        events = by_device[features.device_id]
        assert features.events_24h == sum(e["occurred_at"] >= t1 for e in events)
        assert features.distinct_subjects_30d == len(
            {e["subject_id"] for e in events if e["occurred_at"] >= t30}
        )
        assert features.credit_requests_7d == sum(
            e["use_case"] == "credit_request" and e["occurred_at"] >= t7 for e in events
        )
        assert features.first_seen_at == min(e["occurred_at"] for e in events)


def test_no_look_ahead_and_no_labels(batch: LakeBatch, lake: Path) -> None:
    snapshot = compute_snapshot(open_lake(lake), AS_OF)
    assert all(s.last_event_at < AS_OF for s in snapshot.subjects)
    assert any(at >= AS_OF for at in batch.columns["occurred_at"])  # there were later events
    for sql in (lake_features._SUBJECTS, lake_features._DEVICES, lake_features._EVENT_COLUMNS):
        assert "label_" not in sql


def test_device_farm_stands_out(lake: Path) -> None:
    end = datetime(2026, 12, 16, 3, tzinfo=UTC)
    snapshot = compute_snapshot(open_lake(lake), end)
    farm = (
        open_lake(lake)
        .execute(
            "SELECT device_id FROM auth_events WHERE label_scenario = 'credit_abuse' "
            "GROUP BY 1 ORDER BY count(DISTINCT subject_id) DESC LIMIT 1"
        )
        .fetchone()
    )
    assert farm is not None
    devices = {d.device_id: d for d in snapshot.devices}
    legit = [d.distinct_subjects_30d for d in snapshot.devices if d.device_id != farm[0]]
    assert devices[farm[0]].distinct_subjects_30d >= 3
    assert sorted(legit)[len(legit) // 2] == 1  # a typical device has one subject


def test_missing_event_tables(tmp_path: Path) -> None:
    (tmp_path / "cost_events" / "dt=2026-12-16").mkdir(parents=True)
    import pyarrow as pa
    import pyarrow.parquet as pq

    pq.write_table(
        pa.table({"x": [1]}), tmp_path / "cost_events" / "dt=2026-12-16" / "part-0.parquet"
    )
    with pytest.raises(FileNotFoundError, match="no event table"):
        compute_snapshot(open_lake(tmp_path), AS_OF)


def test_empty_window_gives_an_empty_snapshot(lake: Path) -> None:
    snapshot = compute_snapshot(open_lake(lake), datetime(2020, 1, 1, tzinfo=UTC))
    assert snapshot.subjects == ()
    assert snapshot.devices == ()


async def test_exported_decisions_are_a_source(batch: LakeBatch, tmp_path: Path) -> None:
    from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
    from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
    from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
    from orchestrator.application.lake_export import LakeExporter
    from orchestrator.infra.lake import ParquetLakeSink
    from tests.lake_helpers import history, runtime_with

    audit, costs, challenges = InMemoryAuditLog(), InMemoryCostLedger(), InMemoryChallengeStore()
    stores = (audit, costs, InMemoryDecisionJournal(audit, costs, challenges), challenges)
    await history(runtime_with(stores), decisions=2)  # events at 2026-12-15 12:00 UTC
    write_lake(batch, tmp_path)
    await LakeExporter(audit=audit, costs=costs, sink=ParquetLakeSink(tmp_path)).export()

    snapshot = compute_snapshot(open_lake(tmp_path), datetime(2026, 12, 16, tzinfo=UTC))
    subjects = {s.subject_id: s for s in snapshot.subjects}
    assert subjects["s-0"].events_24h == 1
    assert subjects["subj-synthetic-0001"].events_24h == 1
    assert {"dev-demo-emulator", "dev-synthetic-0001"} <= {d.device_id for d in snapshot.devices}
    write_lake(batch, tmp_path / "synthetic-only")
    alone = compute_snapshot(
        open_lake(tmp_path / "synthetic-only"), datetime(2026, 12, 16, tzinfo=UTC)
    )
    assert len(snapshot.subjects) == len(alone.subjects) + 3


def test_lakes_without_context_columns_still_materialize(tmp_path: Path) -> None:
    """Lakes written before ADR-0023 have no network or location: the lists stay empty."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE auth_events AS SELECT 'subj-1' AS subject_id, 'dev-1' AS device_id, "
        "'login' AS use_case, NULL::DECIMAL(12,4) AS value_brl, "
        "TIMESTAMPTZ '2026-12-10 10:00:00+00' AS occurred_at"
    )
    (features,) = compute_snapshot(connection, AS_OF).subjects
    assert features.networks_90d == ()
    assert features.places_90d == ()
    assert [d.device_id for d in features.devices_first_seen] == ["dev-1"]


def _decisions(connection: duckdb.DuckDBPyConnection, *, with_scenario: bool) -> None:
    connection.execute(
        "CREATE TABLE decisions AS SELECT * FROM (VALUES "
        "('bank-cust-1', 'bank-dev-a', 'login', NULL::DECIMAL(12,4), "
        "TIMESTAMPTZ '2026-12-10 10:00:00+00', 'wifi:0123456789abcdef', -23.5, -46.6, "
        "NULL::VARCHAR), "
        "('bank-cust-1', 'bank-dev-b', 'login', NULL, TIMESTAMPTZ '2026-12-10 11:00:00+00', "
        "'wifi:fedcba9876543210', -22.9, -43.2, 'travel')"
        ") AS t(subject_id, device_id, use_case, value_brl, occurred_at, network_id, geo_lat, "
        "geo_lon, app_scenario)"
    )
    if not with_scenario:
        connection.execute("ALTER TABLE decisions DROP COLUMN app_scenario")


def test_demo_scenario_events_never_feed_a_feature() -> None:
    """ADR-0052 §3: a scenario event (``app_scenario`` set) is not learned from."""
    connection = duckdb.connect()
    _decisions(connection, with_scenario=True)
    (features,) = compute_snapshot(connection, AS_OF).subjects
    assert features.events_24h == 1
    assert features.networks_90d == ("wifi:0123456789abcdef",)
    assert [d.device_id for d in features.devices_first_seen] == ["bank-dev-a"]
    devices = compute_snapshot(connection, AS_OF).devices
    assert [d.device_id for d in devices] == ["bank-dev-a"]
    # The backtest reads features through the same query, restricted to ids.
    restricted = compute_snapshot(connection, AS_OF, device_ids=["bank-dev-b"])
    assert restricted.devices == ()


def test_decisions_without_the_scenario_column_are_all_real() -> None:
    """Lakes exported before ADR-0052 have no ``app_scenario``: every row counts."""
    connection = duckdb.connect()
    _decisions(connection, with_scenario=False)
    (features,) = compute_snapshot(connection, AS_OF).subjects
    assert features.events_24h == 2
