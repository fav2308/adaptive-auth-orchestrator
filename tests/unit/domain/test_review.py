"""Review verdict facts (ADR-0021)."""

from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from orchestrator.domain.review import CaseOpinion, ReviewVerdict, Verdict
from tests.factories import FIXED_NOW


def make_verdict(**overrides: Any) -> ReviewVerdict:
    data: dict[str, Any] = {
        "verdict_id": UUID(int=1),
        "event_id": UUID(int=2),
        "decision_audit_id": UUID(int=3),
        "consumer_id": "cards-app",
        "verdict": Verdict.FRAUD,
        "reviewer": "analyst-01",
        "decided_at": FIXED_NOW,
    }
    data.update(overrides)
    return ReviewVerdict(**data)


def test_agreement_with_the_agent() -> None:
    assert make_verdict().agreed_with_agent is None
    seen = {"opinion_proposal_id": UUID(int=9)}
    assert make_verdict(**seen, agent_recommendation=Verdict.FRAUD).agreed_with_agent is True
    assert (
        make_verdict(**seen, agent_recommendation=Verdict.INCONCLUSIVE).agreed_with_agent is False
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"opinion_proposal_id": UUID(int=9)},
        {"agent_recommendation": Verdict.FRAUD},
        {"reviewer": "ana@example.com"},
        {"notes": "cliente CPF 123.456.789-09"},
        {"verdict": "maybe"},
    ],
)
def test_invalid_verdicts(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_verdict(**overrides)


def test_opinion_needs_evidence_and_ignores_extra_keys() -> None:
    opinion = CaseOpinion.model_validate(
        {
            "recommendation": "fraud",
            "confidence": "high",
            "rationale": "r",
            "evidence": [{"source": "decision", "fact": "f", "weight": 3}],
            "extra": 1,
        }
    )
    assert opinion.recommendation is Verdict.FRAUD
    with pytest.raises(ValidationError):
        CaseOpinion.model_validate(
            {"recommendation": "fraud", "confidence": "high", "rationale": "r", "evidence": []}
        )
