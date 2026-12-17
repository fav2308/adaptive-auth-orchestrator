"""Tracing settings and ``tracing purge`` (ADR-0037)."""

import argparse
from datetime import timedelta
from typing import Any

import pytest

from orchestrator import cli, cli_tracing
from orchestrator.adapters.llm_tracer_langfuse import LangfuseTracer
from orchestrator.bootstrap import llm_tracer
from orchestrator.config import Settings, get_settings
from tests.factories import FIXED_NOW

ON: dict[str, Any] = {
    "langfuse_host": "http://langfuse-web:3000",
    "langfuse_public_key": "pk-lf-test",
    "langfuse_secret_key": "sk-lf-test-not-secret",
}


def test_tracing_is_off_unless_host_and_both_keys_are_set() -> None:
    assert llm_tracer(Settings(_env_file=None)) is None
    tracer = llm_tracer(Settings(_env_file=None, **ON))
    assert isinstance(tracer, LangfuseTracer) and tracer.host == "http://langfuse-web:3000"
    with pytest.raises(ValueError, match="together"):
        llm_tracer(Settings(_env_file=None, langfuse_host="http://x"))


class _Purger:
    host = "http://langfuse-web:3000"

    def __init__(self) -> None:
        self.cutoffs: list[Any] = []

    async def purge(self, older_than: Any) -> int:
        self.cutoffs.append(older_than)
        return 7


async def test_purge_deletes_what_is_older_than_the_retention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    purger = _Purger()
    monkeypatch.setattr(cli_tracing, "llm_tracer", lambda _s: purger)
    settings = Settings(_env_file=None, trace_retention_days=30)
    out = await cli_tracing.run_tracing(argparse.Namespace(days=None), settings, lambda: FIXED_NOW)
    assert "delete 7 trace(s)" in out
    await cli_tracing.run_tracing(argparse.Namespace(days=3), settings, lambda: FIXED_NOW)
    assert purger.cutoffs == [FIXED_NOW - timedelta(days=30), FIXED_NOW - timedelta(days=3)]
    with pytest.raises(ValueError, match="at least 1"):
        await cli_tracing.run_tracing(argparse.Namespace(days=0), settings)


def test_purge_without_tracing_is_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("HOST", "PUBLIC_KEY", "SECRET_KEY"):
        monkeypatch.delenv(f"AAO_LANGFUSE_{name}", raising=False)
    get_settings.cache_clear()
    try:
        assert cli.main(["tracing", "purge"]) == 1
    finally:
        get_settings.cache_clear()
    assert "tracing is off" in capsys.readouterr().err
