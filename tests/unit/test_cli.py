from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest

from orchestrator import cli
from orchestrator.adapters.price_catalog_memory import SYNTHETIC_PRICE_FILE
from orchestrator.domain.pricing import PriceVersion, check_new_version


class _Engine:
    disposed = 0

    async def dispose(self) -> None:
        _Engine.disposed += 1


class _Repo:
    store: ClassVar[list[PriceVersion]] = []

    def __init__(self, engine: Any) -> None:
        pass

    async def versions(self) -> list[PriceVersion]:
        return list(self.store)

    async def add(self, version: PriceVersion, loaded_at: datetime) -> bool:
        if not check_new_version(self.store, version):
            return False
        self.store.append(version)
        return True


@pytest.fixture(autouse=True)
def _fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    _Repo.store = []
    monkeypatch.setattr(cli, "create_engine", lambda url: _Engine())
    monkeypatch.setattr(cli, "PostgresPriceRepository", _Repo)


def test_seed_list_and_idempotent_reload(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--database-url", "postgresql://x/y", "prices", "list"]) == 0
    assert "no price versions loaded" in capsys.readouterr().out

    assert cli.main(["prices", "seed", "--approved-by", "po"]) == 0
    assert "synthetic-2026-12 loaded" in capsys.readouterr().out
    assert cli.main(["prices", "load", str(SYNTHETIC_PRICE_FILE), "--approved-by", "po"]) == 0
    assert "already loaded (unchanged)" in capsys.readouterr().out

    assert cli.main(["prices", "list"]) == 0
    out = capsys.readouterr().out
    assert "synthetic-2026-12" in out
    assert "approved_by=po" in out
    assert "items=7" in out


def test_rule_violation_exits_with_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["prices", "seed", "--approved-by", "po"])
    backdated = tmp_path / "back.toml"
    backdated.write_text(
        'price_version = "v-back"\nvalid_from = 2026-11-01T00:00:00Z\n'
        '[[prices]]\nitem = "bureau_check"\nprovider = "bureau-sim"\nunit_cost_brl = "0.1"\n'
    )
    assert cli.main(["prices", "load", str(backdated), "--approved-by", "po"]) == 1
    assert "only move forward" in capsys.readouterr().err
    assert cli.main(["prices", "load", str(tmp_path / "missing.toml"), "--approved-by", "po"]) == 1


def test_approver_is_required() -> None:
    with pytest.raises(SystemExit):
        cli.main(["prices", "seed"])
