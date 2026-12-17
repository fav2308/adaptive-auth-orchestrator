"""Synthetic load check of the decision latency (ADR-0030, step 4)."""

import json
from pathlib import Path
from typing import Any

import pytest

from orchestrator import cli_providers
from orchestrator.application.idempotency import IdempotentResult
from orchestrator.application.load_check import (
    LoadCheckResult,
    percentile,
    render_markdown,
    run_load_check,
    synthetic_events,
)
from orchestrator.bootstrap import build_runtime
from orchestrator.cli import main
from orchestrator.config import Settings


class _Scripted:
    """Answers decisions in order: a latency (ms) and an answer, or an exception."""

    def __init__(self, clock: list[float], script: list[Any]) -> None:
        self.clock, self.script = clock, script

    async def decide(self, event: Any) -> IdempotentResult:
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        latency, answer = step
        self.clock[0] += latency / 1000
        return IdempotentResult(response=answer, replayed=False)


def test_percentile() -> None:
    assert percentile([10.0], 0.95) == 10
    assert percentile([0.0, 10.0], 0.5) == 5
    assert percentile([float(n) for n in range(101)], 0.95) == 95


def test_synthetic_events_cycle_through_the_journeys() -> None:
    events = synthetic_events(10)
    assert len({e.event_id for e in events}) == 10
    assert len({e.subject_id for e in events}) == 10
    assert [e.context.use_case.value for e in events[:5]] == [
        "login", "pix", "login", "credit_request", "profile_change"
    ]  # fmt: skip


async def test_latencies_degraded_answers_and_errors() -> None:
    clock = [0.0]
    ok = {"degraded": False, "reason_codes": []}
    slow = {"degraded": True, "reason_codes": ["BUREAU_SIGNAL_UNAVAILABLE", "OTHER"]}
    decisions: Any = _Scripted(
        clock, [(100, ok), (200, slow), (400, ok), RuntimeError("boom"), (100, {})]
    )
    result = await run_load_check(
        decisions, synthetic_events(5), concurrency=1, budget_ms=300, clock=lambda: clock[0]
    )
    assert result.errors == 1 and result.degraded == 1
    assert result.unavailable == {"BUREAU_SIGNAL_UNAVAILABLE": 1}
    assert result.p50_ms == 150 and result.max_ms == 400
    assert result.p95_ms == pytest.approx(370)
    assert result.throughput_per_s == 6.2  # 5 events in 0.8 s
    assert not result.passed
    text = render_markdown(result, profile="sla", scale=1.0)
    assert "**FAIL**" in text and "BUREAU_SIGNAL_UNAVAILABLE 1" in text


async def test_a_real_runtime_meets_the_budget() -> None:
    runtime = build_runtime(Settings(sim_latency_profile="sla"))
    result = await run_load_check(
        runtime.decisions, synthetic_events(60), concurrency=20, budget_ms=300
    )
    assert result.passed and result.errors == 0 and result.degraded == 0
    assert result.by_use_case == {
        "credit_request": 12, "login": 24, "pix": 12, "profile_change": 12
    }  # fmt: skip
    assert "**Pass**" in render_markdown(result, profile="sla", scale=1.0)


async def test_bad_arguments() -> None:
    runtime = build_runtime(Settings())
    with pytest.raises(ValueError, match="concurrency"):
        await run_load_check(runtime.decisions, synthetic_events(1), concurrency=0, budget_ms=1)
    with pytest.raises(ValueError, match="no events"):
        await run_load_check(runtime.decisions, [], concurrency=1, budget_ms=1)


def test_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "load.json"
    args = ["providers", "load-check", "--events", "20", "--concurrency", "10"]
    assert main([*args, "--json", str(out), "--shadow", "none"]) == 0
    assert "**Pass**" in capsys.readouterr().out
    assert json.loads(out.read_text())["events"] == 20

    assert main([*args, "--active", "policy-v9"]) == 1
    assert "unknown policy" in capsys.readouterr().err
    assert main(["providers", "load-check", "--events", "0"]) == 1
    assert "--events" in capsys.readouterr().err

    failing = LoadCheckResult(
        events=1, concurrency=1, budget_ms=300, by_use_case={"login": 1}, errors=0, degraded=0,
        unavailable={}, p50_ms=310, p95_ms=310, p99_ms=310, max_ms=310, throughput_per_s=3,
    )  # fmt: skip

    async def over_budget(*_: Any, **__: Any) -> LoadCheckResult:
        return failing

    monkeypatch.setattr(cli_providers, "run_load_check", over_budget)
    assert main(args) == 2
    captured = capsys.readouterr()
    assert "**FAIL**" in captured.out
    assert "alert: decision p95 over budget" in captured.err
