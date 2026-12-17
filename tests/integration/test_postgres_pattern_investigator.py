"""Pattern investigator on Postgres: a lake, the fake LLM, a report kept as a proposal."""

import asyncio
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator import cli
from orchestrator.adapters.agent_store_postgres import PostgresAgentStore

pytestmark = pytest.mark.integration


async def test_investigate_cli_on_postgres(
    engine: AsyncEngine,
    database_url: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from uuid import UUID

    monkeypatch.setenv("AAO_LLM_BACKEND", "fake")
    cli.get_settings.cache_clear()
    try:
        url = ["--database-url", database_url]
        lake = tmp_path / "lake"
        gen = ["lake", "generate", "--out", str(lake), "--events", "3000", "--subjects", "200"]
        assert await asyncio.to_thread(cli.main, [*gen, "--days", "10", "--fraud-rate", "0.1"]) == 0
        assert (
            await asyncio.to_thread(cli.main, [*url, "prices", "seed", "--approved-by", "ops"]) == 0
        )
        assert (
            await asyncio.to_thread(cli.main, [*url, "consumers", "seed", "--approved-by", "ops"])
            == 0
        )
        capsys.readouterr()

        args = [*url, "patterns", "investigate", "--use-case", "pix", "--by", "analyst-01"]
        # The CLI runs its own event loop: in a thread, apart from this test's.
        assert await asyncio.to_thread(cli.main, [*args, "--lake", str(lake), "--scheduled"]) == 0
        out = capsys.readouterr().out
        assert out.startswith("pix: ")
        assert "A proposal: nothing was changed." in out
        run_id = UUID(out.split("run ")[-1].split(" ")[0])
        store = PostgresAgentStore(engine)
        run = await store.run(run_id)
        assert run is not None and run.agent == "pattern-investigator"
        (proposal,) = await store.proposals(run_id)
        assert proposal.kind == "pattern_report"
    finally:
        cli.get_settings.cache_clear()
