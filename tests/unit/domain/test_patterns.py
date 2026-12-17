"""Evidence rule of the pattern investigator (ADR-0035)."""

from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.domain.patterns import (
    Finding,
    PatternAnswer,
    PatternThresholds,
    check_answer,
)


def finding(number: int, detector: str = "pix_burst") -> Finding:
    return Finding(
        finding_id=f"F{number}",
        detector=detector,
        title=f"achado {number}",
        entities=1,
        events=3,
        metrics={},
        examples=({"ref": f"subj-{number}"},),
    )


def answer(*cited: list[str]) -> PatternAnswer:
    return PatternAnswer(
        summary="resumo",
        hypotheses=[hypothesis(i, ids) for i, ids in enumerate(cited)],
    )


def hypothesis(number: int, ids: list[str]) -> Any:
    return {
        "title": f"H{number}",
        "finding_ids": ids,
        "explanation": "e",
        "suggested_action": "a",
        "confidence": "medium",
    }


def test_every_hypothesis_cites_known_findings_and_every_finding_is_read() -> None:
    findings = [finding(1), finding(2), finding(10)]
    assert check_answer(answer(["F1", "F2"], ["F10"]), findings) == []
    assert check_answer(answer(["F1", "F9"], ["F2", "F10"]), findings) == [
        "hypothesis 1 cites unknown findings: F9"
    ]
    assert check_answer(answer(["F10"]), findings) == [
        "findings not covered by any hypothesis: F1, F2"
    ]


def test_answer_shape() -> None:
    with pytest.raises(ValidationError, match="distinct titles"):
        PatternAnswer(summary="s", hypotheses=[hypothesis(1, ["F1"]), hypothesis(1, ["F2"])])
    with pytest.raises(ValidationError):
        answer([])  # a hypothesis without evidence
    with pytest.raises(ValidationError):
        answer(*[["F1"]] * 6)  # at most 5
    with pytest.raises(ValidationError):
        PatternAnswer(summary="s", hypotheses=[])
    with pytest.raises(ValidationError):
        Finding.model_validate({**finding(1).model_dump(), "finding_id": "X1"})


def test_thresholds() -> None:
    assert PatternThresholds().device_subjects == 5
    with pytest.raises(ValidationError):
        PatternThresholds(burst_minutes=0)
    with pytest.raises(ValidationError):
        PatternThresholds(examples=21)
