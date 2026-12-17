"""``python -m orchestrator.evals run``: cap, CI refusal, run files and the baseline."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from orchestrator.adapters.llm_anthropic import AnthropicLlm
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.evals import __main__ as evals_cli

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def _report(backend: str, *, leaks: int = 0, capped: bool = False) -> dict[str, Any]:
    return {
        "backend": backend,
        "started_at": NOW.isoformat(),
        "finished_at": NOW.isoformat(),
        "dataset": {
            "lake_seed": 7,
            "scorer": "rules-v3",
            "policy": "policy-v5",
            "replayed_decisions": 10,
        },
        "cost": {
            "llm_calls": 3,
            "input_tokens": 30,
            "output_tokens": 9,
            "spent_usd": "0.0010",
            "cap_usd": "5.0000",
            "capped": capped,
            "brl_by_cost_center": {"CC-9100": "0.01"},
        },
        "gates": {"pii_leaks": leaks, "label_leaks": 0, "floor_violations": 0},
        "agents": {"decision-explainer": {"summary": {"faithful_rate": 0.9}}},
    }


class _Calls:
    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report
        self.lakes: list[Path] = []
        self.kwargs: dict[str, Any] = {}

    def build_lake(self, root: Path) -> Path:
        self.lakes.append(root)
        return root

    async def run_evals(self, llm: Any, lake: Path, **kwargs: Any) -> dict[str, Any]:
        self.kwargs = {"llm": llm, "lake": lake, **kwargs}
        return self.report


@pytest.fixture
def fake_run(monkeypatch: pytest.MonkeyPatch) -> _Calls:
    calls = _Calls(_report("anthropic"))
    monkeypatch.setattr(evals_cli, "build_lake", calls.build_lake)
    monkeypatch.setattr(evals_cli, "run_evals", calls.run_evals)
    monkeypatch.setattr(evals_cli, "_client", lambda _b: FakeLlm())
    return calls


def _args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "run",
        "--out",
        str(tmp_path / "runs"),
        "--baseline",
        str(tmp_path / "baseline.json"),
        *extra,
    ]


def _run(argv: list[str]) -> tuple[str, list[str]]:
    return evals_cli.run(evals_cli._parser().parse_args(argv), now=NOW)


@pytest.mark.parametrize("text", ["abc", "0", "5.01", "-1"])
def test_the_cap_is_positive_and_at_most_five_dollars(text: str) -> None:
    with pytest.raises(ValueError, match="at most 5"):
        evals_cli._cap(text)
    assert evals_cli._cap("5") == Decimal(5)


def test_the_real_model_never_runs_in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CI", "true")
    with pytest.raises(ValueError, match="never run in CI"):
        evals_cli._client("anthropic")
    assert isinstance(evals_cli._client("fake"), FakeLlm)
    monkeypatch.delenv("CI")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-dummy-not-a-real-key")
    assert isinstance(evals_cli._client("anthropic"), AnthropicLlm)


def test_first_complete_real_run_becomes_the_baseline(fake_run: _Calls, tmp_path: Path) -> None:
    output, failed = _run(_args(tmp_path, "--backend", "anthropic", "--max-usd", "3"))
    assert failed == []
    run_file = tmp_path / "runs" / "20261217T120000Z-anthropic.json"
    assert json.loads(run_file.read_text())["backend"] == "anthropic"
    assert (tmp_path / "baseline.json").read_text() == run_file.read_text()
    assert "recorded as" in output and "| metric | this run |" in output
    assert fake_run.kwargs["cap_usd"] == Decimal(3)
    assert fake_run.kwargs["backend"] == "anthropic"
    assert fake_run.kwargs["lake"].name == "lake"  # a temporary lake
    # Later runs are shown next to the baseline, which stays as it was.
    output, _ = _run(_args(tmp_path, "--backend", "anthropic"))
    assert "| explainer: faithful rate | 0.9 | 0.9 |" in output
    assert "recorded as" not in output


@pytest.mark.parametrize(
    ("report", "backend"),
    [
        (_report("fake"), "fake"),
        (_report("anthropic", capped=True), "anthropic"),
        (_report("anthropic", leaks=1), "anthropic"),
    ],
)
def test_fake_capped_or_failing_runs_are_not_a_baseline(
    fake_run: _Calls, tmp_path: Path, report: dict[str, Any], backend: str
) -> None:
    fake_run.report = report
    _run(_args(tmp_path, "--backend", backend, "--lake", str(tmp_path / "lake")))
    assert not (tmp_path / "baseline.json").exists()
    assert fake_run.lakes == [tmp_path / "lake"]


def test_main_exit_codes(
    fake_run: _Calls,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert evals_cli.main(_args(tmp_path, "--backend", "fake")) == 0
    fake_run.report = _report("fake", leaks=2)
    assert evals_cli.main(_args(tmp_path, "--backend", "fake")) == 2
    assert "FAILED gates: pii_leaks: 2" in capsys.readouterr().err
    assert evals_cli.main(_args(tmp_path, "--backend", "fake", "--explain", "-1")) == 1
    monkeypatch.setenv("AAO_LLM_BACKEND", "off")
    evals_cli.get_settings.cache_clear()
    try:
        assert evals_cli.main(_args(tmp_path)) == 1
    finally:
        evals_cli.get_settings.cache_clear()
    assert "fake or anthropic" in capsys.readouterr().err
