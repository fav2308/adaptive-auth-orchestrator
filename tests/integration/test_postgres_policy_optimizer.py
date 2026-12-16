"""Policy optimizer on Postgres: a lake, the fake LLM, a draft in the real lifecycle."""

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator import cli


def test_optimize_cli_registers_a_draft_on_postgres(
    engine: AsyncEngine,
    database_url: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AAO_LLM_BACKEND", "fake")
    cli.get_settings.cache_clear()
    try:
        url = ["--database-url", database_url]
        lake = tmp_path / "lake"
        gen = ["lake", "generate", "--out", str(lake), "--events", "600", "--subjects", "50"]
        assert cli.main([*gen, "--days", "5", "--fraud-rate", "0.05"]) == 0
        assert cli.main([*url, "prices", "seed", "--approved-by", "ops"]) == 0
        assert cli.main([*url, "consumers", "seed", "--approved-by", "ops"]) == 0
        assert cli.main([*url, "policies", "seed", "--approved-by", "ops"]) == 0
        capsys.readouterr()

        optimize = [*url, "policies", "optimize", "--use-case", "login", "--by", "analyst-01"]
        assert cli.main([*optimize, "--lake", str(lake), "--days", "3"]) == 0
        out = capsys.readouterr().out
        assert out.startswith("login: policy-v1 -> policy-v1-opt-")
        assert "registered as draft" in out
        version = out.split(" -> ")[1].split(" ")[0]

        assert cli.main([*url, "policies", "list"]) == 0
        listed = capsys.readouterr().out
        assert f"{version}\tdraft" in listed
        assert "policy-v1\tactive" in listed
        assert cli.main([*url, "policies", "history"]) == 0
        assert f"{version}\t- -> draft\tapproved_by=policy-optimizer" in capsys.readouterr().out

        # Same lake, same suggestion: nothing new. An unknown base is an error.
        assert cli.main([*optimize, "--lake", str(lake), "--scheduled"]) == 0
        assert "already registered" in capsys.readouterr().out
        assert cli.main([*optimize, "--lake", str(lake), "--base", "policy-x"]) == 1
        assert "not registered" in capsys.readouterr().err
    finally:
        cli.get_settings.cache_clear()
