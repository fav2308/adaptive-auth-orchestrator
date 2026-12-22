import json
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest

from orchestrator import cli
from orchestrator.adapters.consumer_registry_memory import InMemoryConsumerRegistry
from orchestrator.adapters.policy_registry_memory import (
    SYNTHETIC_POLICY_FILES,
    InMemoryPolicyRepository,
)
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
    assert capsys.readouterr().out.count("version 1 loaded") == 5
    assert cli.main(["consumers", "seed", "--approved-by", "po"]) == 0
    assert capsys.readouterr().out.count("unchanged") == 5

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
    assert capsys.readouterr().out.count("loaded") == 4
    assert cli.main(["apikeys", "seed-demo", "--approved-by", "po"]) == 0
    assert capsys.readouterr().out.count("already loaded") == 4

    monkeypatch.setattr(cli, "get_settings", lambda: Settings(environment="production"))
    assert cli.main(["--database-url", "x", "apikeys", "seed-demo", "--approved-by", "po"]) == 1
    assert "AAO_ENVIRONMENT=local" in capsys.readouterr().err


class _PolicyRepo(InMemoryPolicyRepository):
    shared: ClassVar[InMemoryPolicyRepository] = InMemoryPolicyRepository()

    def __new__(cls, engine: Any) -> InMemoryPolicyRepository:  # type: ignore[misc]
        return cls.shared


@pytest.fixture
def policy_repo(monkeypatch: pytest.MonkeyPatch) -> InMemoryPolicyRepository:
    _PolicyRepo.shared = InMemoryPolicyRepository()
    monkeypatch.setattr(cli, "PostgresPolicyRepository", _PolicyRepo)
    return _PolicyRepo.shared


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_policies_seed_activates_v1_once(
    policy_repo: InMemoryPolicyRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(capsys, "policies", "list")[1].strip() == "no policies registered"
    code, out, _ = _run(capsys, "policies", "seed", "--approved-by", "po")
    assert code == 0
    assert "policy-v1: registered as draft" in out
    assert "policy-v2: registered as draft" in out
    assert "policy-v3: registered as draft" in out
    assert "policy-v4: registered as draft" in out
    assert "policy-v5: registered as draft" in out
    assert "policy-v1: draft -> active" in out
    code, out, _ = _run(capsys, "policies", "seed", "--approved-by", "po")
    assert out.count("unchanged") == 5
    assert "active" not in out
    out = _run(capsys, "policies", "list")[1]
    assert "policy-v1\tactive\tsha256=" in out
    assert "policy-v2\tdraft" in out


def test_policies_shadow_activate_rollback_and_history(
    policy_repo: InMemoryPolicyRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(capsys, "policies", "seed", "--approved-by", "po")
    out = _run(capsys, "policies", "shadow", "policy-v2", "--approved-by", "risk")[1]
    assert out.strip() == "policy-v2: draft -> shadow"
    out = _run(capsys, "policies", "unshadow", "policy-v2", "--approved-by", "risk")[1]
    assert out.strip() == "policy-v2: shadow -> draft"
    out = _run(capsys, "policies", "activate", "policy-v2", "--approved-by", "po")[1]
    assert out.splitlines() == ["policy-v1: active -> retired", "policy-v2: draft -> active"]
    out = _run(capsys, "policies", "activate", "policy-v1", "--approved-by", "po")[1]
    assert "policy-v1: retired -> active" in out

    history = _run(capsys, "policies", "history")[1].splitlines()
    assert len(history) == 12  # 5 registrations, seed activation, 6 changes
    assert history[0].endswith("policy-v1\t- -> draft\tapproved_by=po")
    assert "approved_by=risk" in history[6]


def test_policies_errors_exit_with_1(
    policy_repo: InMemoryPolicyRepository, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(capsys, "policies", "history")[1].strip() == "no policy changes"
    code, _, err = _run(capsys, "policies", "activate", "policy-v9", "--approved-by", "po")
    assert (code, "not registered" in err) == (1, True)

    _run(capsys, "policies", "seed", "--approved-by", "po")
    code, _, err = _run(capsys, "policies", "shadow", "policy-v1", "--approved-by", "po")
    assert (code, "cannot go from active to shadow" in err) == (1, True)

    tampered = tmp_path / "v1.toml"
    tampered.write_text(
        SYNTHETIC_POLICY_FILES[0].read_text().replace("max_score = 29", "max_score = 30", 1)
    )
    code, _, err = _run(capsys, "policies", "load", str(tampered), "--approved-by", "po")
    assert (code, "immutable" in err) == (1, True)
    broken = tmp_path / "broken.toml"
    broken.write_text('version = "x"\n')
    assert _run(capsys, "policies", "load", str(broken), "--approved-by", "po")[0] == 1


def test_lake_generate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = [
        "lake",
        "generate",
        "--out",
        str(tmp_path),
        "--events",
        "300",
        "--subjects",
        "50",
        "--days",
        "3",
        "--end-date",
        "2026-12-15",
        "--fraud-rate",
        "0.05",
    ]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "SYNTHETIC lake written" in out
    assert "300 events, seed 42" in out
    assert "account_takeover:" in out
    assert (tmp_path / "_manifest.json").is_file()

    assert cli.main(args) == 1
    assert "overwrite" in capsys.readouterr().err
    assert cli.main([*args, "--overwrite", "--seed", "9"]) == 0
    assert "seed 9" in capsys.readouterr().out


def test_lake_generate_defaults_to_today_and_validates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["lake", "generate", "--out", str(tmp_path), "--subjects", "20", "--days", "1"]
    assert cli.main([*base, "--events", "150"]) == 0
    assert "SYNTHETIC lake written" in capsys.readouterr().out
    assert cli.main([*base, "--events", "5", "--overwrite"]) == 1
    assert "events" in capsys.readouterr().err


def test_lake_export_and_query(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
    from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
    from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
    from tests.lake_helpers import history, runtime_with

    audit, costs, challenges = InMemoryAuditLog(), InMemoryCostLedger(), InMemoryChallengeStore()
    stores = (audit, costs, InMemoryDecisionJournal(audit, costs, challenges), challenges)
    asyncio.run(history(runtime_with(stores), decisions=1))
    monkeypatch.setattr(cli, "create_engine", lambda url: _Engine())
    monkeypatch.setattr(cli, "PostgresAuditLog", lambda engine: audit)
    monkeypatch.setattr(cli, "PostgresCostLedger", lambda engine: costs)

    export = ["--database-url", "postgresql://x/y", "lake", "export", "--out", str(tmp_path)]
    assert cli.main(export) == 0
    out = capsys.readouterr().out
    assert "exported audit sequences 1..4" in out
    assert "decisions: 2" in out
    assert cli.main(export) == 0
    assert "is up to date (audit sequence 4)" in capsys.readouterr().out
    partition = next((tmp_path / "decisions").glob("dt=*"))
    (partition / "part-000000000005-000000000006-0.parquet").write_bytes(b"crashed")
    assert cli.main(export) == 0
    assert "discarded 1 files of an interrupted export" in capsys.readouterr().out
    assert cli.main([*export, "--batch-size", "0"]) == 1
    assert "batch-size" in capsys.readouterr().err

    sql = "SELECT outcome, count(*) AS n FROM decisions GROUP BY 1 ORDER BY 1"
    assert cli.main(["lake", "query", sql, "--lake", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == ["outcome\tn", "allow\t1", "step_up\t1"]
    nulls = "SELECT selected_factor FROM decisions ORDER BY 1 NULLS FIRST"
    assert cli.main(["lake", "query", nulls, "--lake", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == ["selected_factor", "", "otp_whatsapp"]
    assert cli.main(["lake", "query", "SELECT nope FROM decisions", "--lake", str(tmp_path)]) == 1
    assert "nope" in capsys.readouterr().err
    assert cli.main(["lake", "query", "SELECT 1", "--lake", str(tmp_path / "none")]) == 1
    assert "no lake" in capsys.readouterr().err


def test_features_materialize_and_get(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from fakeredis import FakeAsyncRedis

    server = FakeAsyncRedis()
    monkeypatch.setattr(cli.Redis, "from_url", staticmethod(lambda url: server))
    gen = ["lake", "generate", "--out", str(tmp_path), "--events", "400", "--subjects", "40"]
    assert cli.main([*gen, "--days", "3", "--end-date", "2026-12-15"]) == 0
    capsys.readouterr()

    base = ["features", "--redis-url", "redis://fake/0"]
    run = [*base, "materialize", "--lake", str(tmp_path), "--as-of", "2026-12-16T03:00:00+00:00"]
    assert cli.main(run) == 0
    out = capsys.readouterr().out
    assert "features-v2 as of 2026-12-16T03:00:00+00:00:" in out
    assert "keys written" in out

    import json

    subject = (
        cli.open_lake(tmp_path)
        .execute("SELECT subject_id FROM auth_events ORDER BY 1 LIMIT 1")
        .fetchone()
    )
    assert subject is not None
    assert cli.main([*base, "get", "subject", subject[0]]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["subject_id"] == subject[0]
    assert shown["feature_set_version"] == "features-v2"
    assert cli.main([*base, "get", "device", "dev-nope"]) == 0
    assert "unknown (no features)" in capsys.readouterr().out

    naive = [*base, "materialize", "--lake", str(tmp_path), "--as-of", "2026-12-16T03:00:00"]
    assert cli.main(naive) == 1
    assert "time zone" in capsys.readouterr().err
    assert cli.main([*base, "materialize", "--lake", str(tmp_path)]) == 0  # default: now


def test_backtest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = tmp_path / "lake"
    gen = ["lake", "generate", "--out", str(lake), "--events", "600", "--subjects", "50"]
    assert cli.main([*gen, "--days", "10", "--end-date", "2026-12-15", "--fraud-rate", "0.05"]) == 0
    capsys.readouterr()
    report = tmp_path / "report.json"
    args = ["backtest", "--lake", str(lake), "--days", "3", "--json", str(report)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Backtest (SYNTHETIC data)")
    assert "rules-v1+policy-v1 | rules-v2+policy-v1" in out
    # The last Brasília day ends after midnight UTC: the window covers it whole.
    assert "2026-12-14T00:00:00+00:00 .. 2026-12-17T00:00:00+00:00" in out
    saved = json.loads(report.read_text())
    assert [c["name"] for c in saved["candidates"]] == [
        "rules-v1+policy-v1",
        "rules-v2+policy-v1",
        "rules-v3+policy-v1",
        "rules-v3+policy-v3",
        "rules-v3+policy-v4",
        "rules-v3+policy-v5",
    ]
    # Matrix v2 by default (ADR-0031); the bureau is not live unless a go-live is given.
    assert saved["attack_matrix_version"] == "attack-matrix-v3"
    assert saved["face_bureau_since"] is None
    v1 = [*args[:-2], "--attack-matrix", "attack-matrix-v1", "--face-bureau-since", "2026-09-01"]
    assert cli.main([*v1, "--candidate", "rules-v1:policy-v1"]) == 0
    out = capsys.readouterr().out
    assert "Attack matrix: attack-matrix-v1" in out
    assert "accounts opened since 2026-09-01 have a bureau-checked face" in out

    custom = ["backtest", "--lake", str(lake), "--days", "99", "--end-date", "2026-12-14"]
    assert cli.main([*custom, "--refresh-hours", "6", "--candidate", "rules-v2:policy-v2"]) == 0
    out = capsys.readouterr().out
    assert "| Metric | rules-v2+policy-v2 |" in out
    assert "recomputed every 6 h" in out
    assert ".. 2026-12-15T00:00:00+00:00" in out


def test_review_load(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = tmp_path / "lake"
    gen = ["lake", "generate", "--out", str(lake), "--events", "3000", "--subjects", "200"]
    assert cli.main([*gen, "--days", "10", "--end-date", "2026-12-15", "--fraud-rate", "0.1"]) == 0
    capsys.readouterr()
    report = tmp_path / "load.json"
    args = ["review-load", "--lake", str(lake), "--days", "10", "--json", str(report)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Review queue load by hour (SYNTHETIC lake): rules-v3+policy-v5")
    assert "30 min by day (06:00-20:00), 60 min at night" in out
    assert "Assumed handling time 10 min per case; target 95%" in out
    saved = json.loads(report.read_text())
    assert saved["candidate"] == "rules-v3+policy-v5"
    assert len(saved["hours"]) == 24
    assert saved["days"] == 10
    assert sum(h["held_pix"] for h in saved["hours"]) == saved["held_pix"]


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--handle-minutes", "0"], "--handle-minutes"),
        (["--service-level", "1"], "--service-level"),
        (["--handle-minutes", "31"], "shortest review deadline"),
        (["--candidate", "rules-v3:policy-v9"], "unknown policy"),
    ],
)
def test_review_load_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str], message: str
) -> None:
    assert cli.main(["review-load", "--lake", str(tmp_path), *extra]) == 1
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--candidate", "rules-v9:policy-v1"], "unknown scorer"),
        (["--candidate", "rules-v1:policy-v9"], "unknown policy"),
        (["--candidate", "rules-v1"], "unknown policy"),
        (["--refresh-hours", "7"], "--refresh-hours"),
        (["--days", "0"], "--days"),
    ],
)
def test_backtest_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str], message: str
) -> None:
    assert cli.main(["backtest", "--lake", str(tmp_path), *extra]) == 1
    assert message in capsys.readouterr().err


def test_backtest_needs_labeled_events(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert cli.main(["backtest", "--lake", str(tmp_path)]) == 1  # no auth_events at all
    assert "error:" in capsys.readouterr().err
    gen = ["lake", "generate", "--out", str(tmp_path), "--events", "200", "--subjects", "20"]
    assert cli.main([*gen, "--days", "3", "--end-date", "2026-12-15"]) == 0
    monkeypatch.setattr(cli.LakeBacktestSource, "span", lambda self: None)  # no labels
    assert cli.main(["backtest", "--lake", str(tmp_path)]) == 1
    assert "no labeled events" in capsys.readouterr().err


def test_pii_key_prints_a_fresh_key(capsys: pytest.CaptureFixture[str]) -> None:
    import base64

    assert cli.main(["pii-key"]) == 0
    assert len(base64.b64decode(capsys.readouterr().out.strip())) == 32
