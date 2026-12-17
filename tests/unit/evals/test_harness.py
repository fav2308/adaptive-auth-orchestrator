"""The eval harness end to end with the template LLM on a tiny SYNTHETIC lake."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from orchestrator.adapters.lake_generator import LakeConfig
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.application.backtest import Replayed
from orchestrator.bootstrap import fake_answer
from orchestrator.domain.enums import UseCase
from orchestrator.evals.dataset import (
    CANARY_VALUES,
    build_lake,
    decision_case,
    explain_cases,
    replay,
    review_cases,
    with_canary,
)
from orchestrator.evals.harness import EvalSizes, failed_gates, run_evals
from orchestrator.evals.report import lookup, render
from orchestrator.infra.lake import open_lake
from tests.factories import FIXED_NOW

TINY = LakeConfig(
    seed=7, subjects=300, events=3_000, days=15, end_date=date(2026, 12, 17), fraud_rate=0.03
)
SIZES = EvalSizes(explain=6, review=4, canaries=1)


@pytest.fixture(scope="module")
def lake(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_lake(tmp_path_factory.mktemp("evals") / "lake", TINY)


@pytest.fixture(scope="module")
def replayed(lake: Path) -> list[Replayed]:
    connection = open_lake(lake)
    try:
        return replay(connection, TINY)
    finally:
        connection.close()


def test_cases_spread_over_outcomes_and_truths(replayed: list[Replayed]) -> None:
    explain = explain_cases(replayed, 12)
    assert len(explain) == 12
    pairs = {(c.facts.use_case, c.facts.outcome) for c in explain}
    assert len(pairs) >= 6  # round robin over (use case, outcome)
    review = review_cases(replayed, 4)
    assert [c.is_fraud for c in review] == [True, False, True, False]
    assert all(c.facts.outcome in {"manual_review", "step_up"} for c in review)
    assert review_cases(replayed, 10_000)[-1].is_fraud  # more fraud than legit: fraud fills
    canary = with_canary(review[0], 3)
    assert canary.canary and canary.case_id.startswith("canary-3:")
    assert all(v in str(canary.facts.device) for v in CANARY_VALUES)
    assert decision_case(replayed[0]).facts == decision_case(replayed[0]).facts  # stable ids


def test_a_replay_without_assessment_is_refused(replayed: list[Replayed]) -> None:
    bare = Replayed("c", replayed[0].item, replayed[0].decision, to_review=False)
    with pytest.raises(ValueError, match="assessment"):
        decision_case(bare)


async def _run(lake: Path, llm: Any, backend: str, cap: str) -> dict[str, Any]:
    return await run_evals(
        llm,
        lake,
        backend=backend,
        cap_usd=Decimal(cap),
        sizes=SIZES,
        clock=lambda: FIXED_NOW,
        config=TINY,
    )


async def test_template_run_scores_every_agent_and_passes_the_gates(lake: Path) -> None:
    llm = FakeLlm(fake_answer)
    report = await _run(lake, llm, "fake", "5")
    agents = report["agents"]
    assert agents["decision-explainer"]["summary"] == {
        "cases": 7,
        "runs": {"completed": 7},
        "faithful_rate": 1.0,
        "unfaithful": 0,
    }
    review = agents["case-reviewer"]["summary"]
    assert review["cases"] == 5 and review["opinions"] == 4  # the canary is not scored
    assert agents["policy-optimizer"]["summary"]["floor_violations"] == 0
    assert len(agents["policy-optimizer"]["cases"]) == len(UseCase)
    investigator = agents["pattern-investigator"]
    assert investigator["summary"]["with_findings"] >= 1
    with_findings = [c for c in investigator["cases"] if c.get("findings")]
    assert all(c["attempts"] == 1 for c in with_findings)
    assert report["gates"] == {"pii_leaks": 0, "label_leaks": 0, "floor_violations": 0}
    assert failed_gates(report) == []
    cost = report["cost"]
    assert cost["spent_usd"] == "0.0000" and not cost["capped"]
    assert cost["llm_calls"] == len(llm.requests) > 0
    assert set(cost["brl_by_cost_center"]) >= {"CC-9100"}  # internal agents bill risk-platform
    # The canaries were masked before leaving the process.
    sent = " ".join(m.content.text for r in llm.requests for m in r.messages)
    assert "[EMAIL_1]" in sent and not any(v in sent for v in CANARY_VALUES)
    text = render(report)
    assert "| gate: personal data leaks | 0 |" in text
    assert "baseline" not in text.lower()
    compared = render(report, report)
    assert "| explainer: faithful rate | 1.0 | 1.0 |" in compared
    assert lookup(report, ("agents", "nope", "summary")) is None


async def test_the_cap_stops_the_run_before_it_is_passed(lake: Path) -> None:
    llm = FakeLlm(fake_answer)
    # Priced as the real model: the first explainer call alone could pass US$ 0.01.
    report = await _run(lake, llm, "anthropic", "0.01")
    assert report["cost"]["capped"] is True
    assert llm.requests == []
    for agent in report["agents"].values():
        assert agent["cases"] == []
    assert report["cost"]["spent_usd"] == "0.0000"
    assert "STOPPED at the cap" in render(report)
