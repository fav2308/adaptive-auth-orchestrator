from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from orchestrator.adapters.lake_generator import LakeBatch, LakeConfig, generate
from orchestrator.infra.lake import (
    AUTH_EVENTS,
    MANIFEST,
    LakeExistsError,
    open_lake,
    read_manifest,
    write_lake,
)

CONFIG = LakeConfig(
    seed=3, subjects=100, events=1000, days=5, end_date=date(2026, 12, 15), fraud_rate=0.05
)


@pytest.fixture(scope="module")
def batch() -> LakeBatch:
    return generate(CONFIG)


def test_write_and_query(batch: LakeBatch, tmp_path: Path) -> None:
    path = write_lake(batch, tmp_path / "lake")
    assert path == tmp_path / "lake" / AUTH_EVENTS
    partitions = sorted(p.name for p in path.iterdir())
    assert partitions[0].startswith("dt=")
    assert len(partitions) in (5, 6)  # 5 Brasília days span 5 or 6 UTC dates

    connection = open_lake(tmp_path / "lake")
    count, fraud, total = (
        connection.execute(
            "SELECT count(*), sum(label_is_fraud::INT), sum(value_brl) FROM auth_events"
        ).fetchone()
        or ()
    )
    kind = connection.execute("SELECT typeof(value_brl) FROM auth_events LIMIT 1").fetchone()
    assert kind == ("DECIMAL(12,4)",)
    assert count == CONFIG.events
    assert fraud == sum(batch.columns["label_is_fraud"])
    assert total == sum(v for v in batch.columns["value_brl"] if v is not None)
    assert isinstance(total, Decimal)
    mismatched = connection.execute(
        "SELECT count(*) FROM auth_events WHERE dt <> strftime(occurred_at AT TIME ZONE 'UTC', "
        "'%Y-%m-%d')"
    ).fetchone()
    assert mismatched == (0,)
    assert read_manifest(tmp_path / "lake") == batch.manifest()


def test_existing_lake_needs_overwrite(batch: LakeBatch, tmp_path: Path) -> None:
    write_lake(batch, tmp_path)
    with pytest.raises(LakeExistsError, match="overwrite"):
        write_lake(batch, tmp_path)
    smaller = generate(CONFIG.model_copy(update={"days": 1, "events": 200}))
    write_lake(smaller, tmp_path, overwrite=True)
    connection = open_lake(tmp_path)
    assert connection.execute("SELECT count(*) FROM auth_events").fetchone() == (200,)
    assert read_manifest(tmp_path)["rows"] == 200


def test_never_deletes_a_directory_it_did_not_create(batch: LakeBatch, tmp_path: Path) -> None:
    foreign = tmp_path / AUTH_EVENTS
    foreign.mkdir()
    (foreign / "keep.txt").write_text("not ours")
    with pytest.raises(LakeExistsError, match=MANIFEST):
        write_lake(batch, tmp_path, overwrite=True)
    assert (foreign / "keep.txt").exists()


def test_path_with_quote(batch: LakeBatch, tmp_path: Path) -> None:
    root = tmp_path / "it's"
    write_lake(batch, root)
    assert open_lake(root).execute("SELECT count(*) FROM auth_events").fetchone() == (1000,)


def test_missing_lake(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no lake"):
        open_lake(tmp_path)
