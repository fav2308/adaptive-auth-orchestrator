from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest

from orchestrator import cli
from orchestrator.adapters.consumer_registry_memory import InMemoryConsumerRegistry
from orchestrator.adapters.price_catalog_memory import SYNTHETIC_PRICE_FILE
from orchestrator.application.clock import utc_now
from orchestrator.config import Settings
from orchestrator.domain.api_key import ApiKey, authenticate
from orchestrator.domain.consumer import Consumer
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


class _ConsumerRepo:
    store: ClassVar[InMemoryConsumerRegistry] = InMemoryConsumerRegistry()

    def __init__(self, engine: Any) -> None:
        pass

    async def latest(self) -> list[Consumer]:
        return list(self.store.consumers)

    async def add(self, proposed: Consumer, loaded_at: datetime) -> Consumer | None:
        return self.store.add(proposed)


class _KeyRepo:
    store: ClassVar[dict[str, ApiKey]] = {}

    def __init__(self, engine: Any) -> None:
        pass

    async def all(self) -> list[ApiKey]:
        return list(self.store.values())

    async def add(self, key: ApiKey) -> bool:
        if key.key_id in self.store:
            return False
        self.store[key.key_id] = key
        return True

    async def revoke(self, key_id: str, revoked_by: str, at: datetime) -> bool:
        key = self.store[key_id]
        if key.revoked_at is not None:
            return False
        self.store[key_id] = key.model_copy(update={"revoked_at": at})
        return True


@pytest.fixture(autouse=True)
def _fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    _Repo.store = []
    _ConsumerRepo.store = InMemoryConsumerRegistry()
    monkeypatch.setattr(cli, "create_engine", lambda url: _Engine())
    monkeypatch.setattr(cli, "PostgresPriceRepository", _Repo)
    monkeypatch.setattr(cli, "PostgresConsumerRepository", _ConsumerRepo)
    _KeyRepo.store = {}
    monkeypatch.setattr(cli, "PostgresApiKeyRepository", _KeyRepo)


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


def test_consumers_seed_list_and_new_version(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["consumers", "list"]) == 0
    assert "no consumers loaded" in capsys.readouterr().out
    assert cli.main(["consumers", "seed", "--approved-by", "po"]) == 0
    assert capsys.readouterr().out.count("version 1 loaded") == 3
    assert cli.main(["consumers", "seed", "--approved-by", "po"]) == 0
    assert capsys.readouterr().out.count("unchanged") == 3

    changed = tmp_path / "c.toml"
    changed.write_text(
        '[[consumers]]\nconsumer_id = "pix-app"\ncost_center = "CC-3300"\n'
        'business_unit = "payments"\nallowed_use_cases = ["login", "pix"]\n'
        'monthly_budget_brl = "80000.00"\n[consumers.policy_overrides.pix]\n'
        "deny_from_score = 80\n"
    )
    assert cli.main(["consumers", "load", str(changed), "--approved-by", "risk-team"]) == 0
    assert "pix-app: version 2 loaded" in capsys.readouterr().out
    assert cli.main(["consumers", "list"]) == 0
    out = capsys.readouterr().out
    assert "pix-app\tv2" in out
    assert "overrides=pix" in out
    assert "approved_by=risk-team" in out

    empty = tmp_path / "empty.toml"
    empty.write_text("")
    assert cli.main(["consumers", "load", str(empty), "--approved-by", "po"]) == 0
    assert "no consumers in file" in capsys.readouterr().out


def test_apikeys_create_list_revoke(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["apikeys", "list"]) == 0
    assert "no API keys" in capsys.readouterr().out
    assert cli.main(["apikeys", "create", "--consumer", "cards-app", "--approved-by", "po"]) == 1
    assert "not registered" in capsys.readouterr().err

    cli.main(["consumers", "seed", "--approved-by", "po"])
    capsys.readouterr()
    assert cli.main(["apikeys", "create", "--consumer", "cards-app", "--approved-by", "po"]) == 0
    header, plaintext, warning = capsys.readouterr().out.strip().splitlines()
    key_id = header.split()[0].removeprefix("key_id=")
    assert "cannot be shown again" in warning
    assert authenticate(plaintext, _KeyRepo.store[key_id], utc_now()) == "cards-app"

    assert cli.main(["apikeys", "list"]) == 0
    listing = capsys.readouterr().out
    assert key_id in listing
    assert "active" in listing
    assert plaintext not in listing

    assert cli.main(["apikeys", "revoke", key_id, "--approved-by", "po"]) == 0
    assert "revoked" in capsys.readouterr().out
    assert cli.main(["apikeys", "revoke", key_id, "--approved-by", "po"]) == 0
    assert "already revoked" in capsys.readouterr().out
    cli.main(["apikeys", "list"])
    assert "revoked=" in capsys.readouterr().out


def test_demo_keys_only_in_local_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["apikeys", "seed-demo", "--approved-by", "po"]) == 0
    assert capsys.readouterr().out.count("loaded") == 3
    assert cli.main(["apikeys", "seed-demo", "--approved-by", "po"]) == 0
    assert capsys.readouterr().out.count("already loaded") == 3

    monkeypatch.setattr(cli, "get_settings", lambda: Settings(environment="production"))
    assert cli.main(["--database-url", "x", "apikeys", "seed-demo", "--approved-by", "po"]) == 1
    assert "AAO_ENVIRONMENT=local" in capsys.readouterr().err
