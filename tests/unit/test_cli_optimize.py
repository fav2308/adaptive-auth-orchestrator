"""`policies optimize`: argument checks, the lake window and the report."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from orchestrator import cli
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.agents.policy_optimizer import Optimization
from orchestrator.bootstrap import fake_answer
from orchestrator.cli_optimize import format_optimization, lake_window
from orchestrator.domain.enums import UseCase
from orchestrator.domain.policy import POLICY_V1
from tests.factories import FIXED_NOW


def test_needs_an_llm(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "llm_client", lambda settings: None)
    args = ["policies", "optimize", "--use-case", "login", "--by", "analyst-01"]
    assert cli.main(args) == 1
    assert "AAO_LLM_BACKEND" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["policies", "optimize", "--use-case", "checkout", "--by", "a"])


class _Span:
    def __init__(self, span: tuple[datetime, datetime] | None) -> None:
        self._span = span

    def span(self) -> tuple[datetime, datetime] | None:
        return self._span


def test_lake_window() -> None:
    first = datetime(2026, 12, 1, 15, tzinfo=UTC)
    last = datetime(2026, 12, 15, 2, tzinfo=UTC)
    window = lake_window(_Span((first, last)), 3, FIXED_NOW)  # type: ignore[arg-type]
    assert (window.start, window.end) == (
        datetime(2026, 12, 13, tzinfo=UTC),
        datetime(2026, 12, 16, tzinfo=UTC),
    )
    whole = lake_window(_Span((first, last)), 99, FIXED_NOW)  # type: ignore[arg-type]
    assert whole.start == datetime(2026, 12, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="--days"):
        lake_window(_Span((first, last)), 0, FIXED_NOW)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="no labeled events"):
        lake_window(_Span(None), 3, FIXED_NOW)  # type: ignore[arg-type]


def _result(**overrides: Any) -> Optimization:
    segment = {"fraud_intercept_rate": 0.5, "legit_friction_rate": 0.1}
    data: dict[str, Any] = {
        "run_id": uuid4(),
        "proposal_id": uuid4(),
        "base_version": "policy-v1",
        "candidate": POLICY_V1.model_copy(update={"version": "policy-v1-opt-abc"}),
        "use_case": UseCase.LOGIN,
        "diff": {
            "changed_scores": 5,
            "stricter_scores": 5,
            "looser_scores": 0,
            "before": [{"max_score": 100, "outcome": "allow"}],
            "after": [
                {"max_score": 95, "outcome": "allow"},
                {"max_score": 100, "outcome": "step_up:low"},
            ],
        },
        "baseline": {"use_case": segment},
        "metrics": {"use_case": {**segment, "fraud_intercept_rate": 0.6}},
        "regressions": (),
        "rationale": "porque sim",
        "expected_effect": "mais interceptação",
        "registered": True,
    }
    data.update(overrides)
    return Optimization(**data)


def test_report() -> None:
    out = format_optimization(_result())
    assert out.startswith("login: policy-v1 -> policy-v1-opt-abc (5 scores change: 5 stricter")
    assert "bands after:  ≤95 allow, ≤100 step_up:low" in out
    assert "| fraud_intercept_rate | 0.5 | 0.6 |" in out
    assert "expected effect: mais interceptação" in out
    assert "registered as draft policy-v1-opt-abc" in out
    assert "policies shadow policy-v1-opt-abc --approved-by <you>" in out
    again = format_optimization(_result(registered=False, expected_effect=""))
    assert "already registered" in again and "expected effect" not in again
    blocked = format_optimization(
        _result(registered=None, regressions=("overall.fraud_intercept_rate: 0.5 -> 0.4",))
    )
    assert "NOT submitted (security regression): overall.fraud_intercept_rate" in blocked


def test_lake_must_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "llm_client", lambda settings: FakeLlm(fake_answer))
    args = ["policies", "optimize", "--use-case", "pix", "--by", "a", "--lake", str(tmp_path)]
    assert cli.main(args) == 1
    assert "no lake at" in capsys.readouterr().err
