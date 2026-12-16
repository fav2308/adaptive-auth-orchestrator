"""`review` CLI commands over an in-memory review service."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import pytest

from orchestrator import cli, cli_review
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.agents.case_review import CaseReviewService
from orchestrator.bootstrap import fake_answer
from orchestrator.config import Settings
from tests.review_helpers import ReviewEnv


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> ReviewEnv:
    env = ReviewEnv(FakeLlm(fake_answer))
    calls: list[Any] = []
    runner = env.service.runner

    @asynccontextmanager
    async def service(
        url: str, settings: Settings, llm: Any, lake: Any = None
    ) -> AsyncIterator[CaseReviewService]:
        calls.append((llm, lake))
        env.service.runner = runner if llm is not None else None
        yield env.service

    monkeypatch.setattr(cli_review, "review_service", service)
    monkeypatch.setattr(cli, "llm_client", lambda settings: FakeLlm(fake_answer))
    env.calls = calls  # type: ignore[attr-defined]
    return env


def test_queue_suggest_decide(env: ReviewEnv, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["review", "queue"]) == 0
    assert capsys.readouterr().out.strip() == "no cases waiting for review"
    event_id, _ = asyncio.run(env.decide())

    assert cli.main(["review", "queue"]) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith(str(event_id))
    assert "credit_request" in line
    assert "agent=no opinion" in line

    assert cli.main(["review", "suggest", str(event_id), "--by", "analyst-01"]) == 0
    out = capsys.readouterr().out
    assert "recommendation: fraud (confidence medium)" in out
    assert "[decision] reason code DEVICE_EMULATOR" in out
    assert "review decide" in out

    assert cli.main(["review", "queue"]) == 0
    assert "agent=fraud (medium)" in capsys.readouterr().out

    decide = ["review", "decide", str(event_id), "--verdict", "fraud", "--by", "analyst-02"]
    assert cli.main([*decide, "--notes", "confirmado"]) == 0
    assert "agreed with the agent" in capsys.readouterr().out
    assert cli.main(decide) == 1
    assert "already reviewed" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["review", "decide", str(uuid4()), "--verdict", "maybe", "--by", "a"])
    assert cli.main(["review", "decide", str(uuid4()), "--verdict", "fraud", "--by", "a"]) == 1
    assert "no manual_review decision" in capsys.readouterr().err


def test_decide_without_opinion_and_suggest_without_llm(
    env: ReviewEnv, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    event_id, _ = asyncio.run(env.decide())
    monkeypatch.setattr(cli, "llm_client", lambda settings: None)
    assert cli.main(["review", "suggest", str(event_id), "--by", "analyst-01"]) == 1
    assert "AAO_LLM_BACKEND" in capsys.readouterr().err
    decide = ["review", "decide", str(event_id), "--verdict", "legitimate", "--by", "analyst-02"]
    assert cli.main(decide) == 0
    assert "(no opinion)" in capsys.readouterr().out
