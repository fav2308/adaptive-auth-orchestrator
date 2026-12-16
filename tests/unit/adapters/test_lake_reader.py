"""Read-only lake reader for agents: no ground truth, no SQL from arguments."""

from datetime import date
from pathlib import Path

import pytest

from orchestrator.adapters.lake_generator import LakeConfig, generate
from orchestrator.adapters.lake_reader_duckdb import DuckDbLakeReader
from orchestrator.agents.tools import lake_tools
from orchestrator.infra.lake import write_lake
from orchestrator.ports.lake_reader import MAX_ROWS, LakeReadError

EVENTS = "auth_events"
CONFIG = LakeConfig(
    seed=5, subjects=40, events=600, days=10, end_date=date(2026, 12, 15), fraud_rate=0.05
)


@pytest.fixture(scope="module")
def reader(tmp_path_factory: pytest.TempPathFactory) -> DuckDbLakeReader:
    root: Path = tmp_path_factory.mktemp("lake")
    write_lake(generate(CONFIG), root)
    return DuckDbLakeReader.open(root)


def test_label_columns_are_invisible(reader: DuckDbLakeReader) -> None:
    columns = reader.schema()["auth_events"]
    assert "subject_id" in columns
    assert "use_case" in columns
    assert not [c for c in columns if c.startswith("label_")]
    rows = reader.rows("auth_events", limit=5)
    assert len(rows) == 5
    assert all(not k.startswith("label_") for row in rows for k in row)


@pytest.mark.parametrize(
    "call",
    [
        lambda r: r.rows("auth_events", columns=["label_is_fraud"]),
        lambda r: r.rows("auth_events", filters={"label_scenario": "ato"}),
        lambda r: r.count_by("auth_events", ["label_attack_id"]),
        lambda r: r.rows("auth_events", columns=["event_id; DROP TABLE x"]),
        lambda r: r.rows("nope"),
        lambda r: r.rows(EVENTS, limit=MAX_ROWS + 1),
        lambda r: r.rows(EVENTS, limit=0),
        lambda r: r.count_by("auth_events", []),
        lambda r: r.rows("auth_events", filters={"use_case": 1.5}),
    ],
)
def test_requests_outside_the_schema_or_limits_are_refused(
    reader: DuckDbLakeReader, call: object
) -> None:
    with pytest.raises(LakeReadError):
        call(reader)  # type: ignore[operator]


def test_filters_are_bound_values_compared_as_text(reader: DuckDbLakeReader) -> None:
    pix = reader.rows("auth_events", filters={"use_case": "pix"}, columns=["use_case"], limit=3)
    assert pix
    assert {r["use_case"] for r in pix} == {"pix"}
    # An injection attempt is just a value that matches nothing.
    assert reader.rows("auth_events", filters={"use_case": "pix' OR '1'='1"}) == []
    emulators = reader.count_by(
        "auth_events", ["device_is_emulator"], filters={"device_is_emulator": True}
    )
    assert all(g["device_is_emulator"] is True for g in emulators)
    first = reader.rows("auth_events", columns=["device_age_days"], limit=1)[0]
    age = first["device_age_days"]
    if age is not None:
        assert reader.rows(
            "auth_events", filters={"device_age_days": int(age)}, columns=["device_age_days"]
        )


def test_values_are_json(reader: DuckDbLakeReader) -> None:
    row = reader.rows("auth_events", filters={"use_case": "pix"}, limit=1)[0]
    assert isinstance(row["occurred_at"], str)
    assert row["value_brl"] is None or isinstance(row["value_brl"], str)


def test_count_by_groups_largest_first(reader: DuckDbLakeReader) -> None:
    groups = reader.count_by("auth_events", ["use_case"])
    counts = [g["row_count"] for g in groups]
    assert counts == sorted(counts, reverse=True)  # type: ignore[type-var]
    assert sum(counts) == CONFIG.events  # type: ignore[arg-type]


async def test_lake_tools_wrap_the_reader(reader: DuckDbLakeReader) -> None:
    tools = lake_tools(reader)
    assert set(tools) == {"lake_schema", "lake_rows", "lake_count_by"}
    schema = await tools["lake_schema"].fn()
    assert isinstance(schema, dict)
    assert "auth_events" in schema
    rows = await tools["lake_rows"].fn("auth_events", limit=2)
    assert isinstance(rows, list)
    assert len(rows) == 2
    groups = await tools["lake_count_by"].fn("auth_events", ["channel"], limit=1)
    assert isinstance(groups, list)
    assert len(groups) == 1
    with pytest.raises(LakeReadError):
        await tools["lake_rows"].fn("auth_events", columns=["label_is_fraud"])


def test_nested_and_unknown_values_become_json() -> None:
    from orchestrator.adapters.lake_reader_duckdb import _json

    assert _json([1, (2, None)]) == [1, [2, None]]
    assert _json({1: {"a": True}}) == {"1": {"a": True}}
    assert _json(b"x") == "b'x'"
