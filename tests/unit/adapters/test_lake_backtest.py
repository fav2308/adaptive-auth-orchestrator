"""Backtest over a small SYNTHETIC lake: labels counted, features point in time."""

from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.lake_backtest import LakeBacktestSource, _labeled, _sim
from orchestrator.adapters.lake_features import compute_snapshot
from orchestrator.adapters.lake_generator import LakeBatch, LakeConfig, generate
from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.backtest import SCORERS, Backtester, Candidate
from orchestrator.domain.sim_check import SimSignal
from orchestrator.infra.lake import open_lake, write_lake
from tests.unit.adapters.test_lake_features import _rows

CONFIG = LakeConfig(
    seed=5, subjects=150, events=4000, days=30, end_date=date(2026, 12, 15), fraud_rate=0.05
)
START = datetime(2026, 12, 9, tzinfo=UTC)
END = datetime(2026, 12, 16, tzinfo=UTC)


@pytest.fixture(scope="module")
def batch() -> LakeBatch:
    return generate(CONFIG)


@pytest.fixture(scope="module")
def source(batch: LakeBatch, tmp_path_factory: pytest.TempPathFactory) -> LakeBacktestSource:
    root: Path = tmp_path_factory.mktemp("lake")
    write_lake(batch, root)
    return LakeBacktestSource(open_lake(root))


def test_events_carry_the_labels_in_time_order(
    batch: LakeBatch, source: LakeBacktestSource
) -> None:
    items = source.events(START, END)
    rows = [r for r in _rows(batch) if START <= r["occurred_at"] < END]
    assert len(items) == len(rows)
    assert sum(i.is_fraud for i in items) == sum(r["label_is_fraud"] for r in rows)
    times = [i.event.timestamp for i in items]
    assert times == sorted(times)
    fraud = next(i for i in items if i.is_fraud)
    assert fraud.scenario != "legitimate"
    assert fraud.attack_id is not None
    first, last = source.span() or (None, None)
    assert first == min(r["occurred_at"] for r in _rows(batch))
    assert last == max(r["occurred_at"] for r in _rows(batch))


def test_features_are_the_online_definition(source: LakeBacktestSource) -> None:
    connection = source._connection
    full = compute_snapshot(connection, START)
    ids = {s.subject_id for s in full.subjects[:10]}
    devices = {d.device_id for d in full.devices[:10]}
    part = source.features(START, ids, devices)
    assert set(part.subjects) <= set(full.subjects)
    assert {s.subject_id for s in part.subjects} == ids
    assert {d.device_id for d in part.devices} == devices


def test_backtest_on_the_lake_is_deterministic(
    batch: LakeBatch, source: LakeBacktestSource
) -> None:
    policy = load_policy_file(POLICIES_DIR / "policy-v1.toml")
    backtester = Backtester(source, SYNTHETIC_CONSUMERS, synthetic_price_catalog())
    candidates = [Candidate(SCORERS["rules-v1"], policy), Candidate(SCORERS["rules-v2"], policy)]
    priced = datetime(2026, 12, 16, tzinfo=UTC)
    first = backtester.run(candidates, START, END, priced_at=priced)
    again = backtester.run(candidates, START, END, priced_at=priced)
    assert first == again
    fraud = sum(r["label_is_fraud"] for r in _rows(batch) if START <= r["occurred_at"] < END)
    for report in first.candidates:
        assert report.overall.fraud_events == fraud
        assert report.overall.events == first.events
        assert sum(m.events for m in report.by_scenario.values()) == first.events
    # Features add points only: v2 never intercepts less fraud than v1 on the same policy.
    v1, v2 = (r.overall for r in first.candidates)
    assert v2.fraud_allowed <= v1.fraud_allowed


def test_empty_or_missing_table_has_no_span() -> None:
    connection = duckdb.connect()
    assert LakeBacktestSource(connection).span() is None
    connection.execute("CREATE TABLE auth_events (occurred_at TIMESTAMPTZ)")
    assert LakeBacktestSource(connection).span() is None


def test_the_carrier_answer_reaches_the_backtest(source: LakeBacktestSource) -> None:
    items = source.events(START, END)
    swaps = [i for i in items if i.scenario == "sim_swap" and i.sim is not None]
    assert swaps
    assert all(i.sim.days_since_change in (0, 1) for i in swaps if i.sim)
    assert _sim({}) == SimSignal()  # a lake from before ADR-0026: no change on record
    assert _sim({"sim_check_up": False, "sim_days_since_change": None}) is None
    assert _sim({"sim_check_up": True, "sim_days_since_change": 3}) == SimSignal(
        days_since_change=3
    )


def test_face_enrollment_reaches_the_backtest(batch: LakeBatch, source: LakeBacktestSource) -> None:
    """ADR-0032: the lake's answer, and lakes from before it read as enrolled."""
    items = source.events(START, END)
    rows = [r for r in _rows(batch) if START <= r["occurred_at"] < END]
    assert sum(not i.face_enrolled for i in items) == sum(not r["face_enrolled"] for r in rows)
    assert any(not i.face_enrolled for i in items)
    old = {k: v for k, v in rows[0].items() if k != "face_enrolled"}
    assert _labeled(old).face_enrolled
    assert not _labeled({**old, "face_enrolled": False}).face_enrolled
