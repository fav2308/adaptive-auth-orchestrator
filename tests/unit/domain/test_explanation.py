"""Explanation facts and faithfulness (ADR-0020)."""

import re
from pathlib import Path
from uuid import UUID

import pytest

from orchestrator.domain.explanation import (
    REASON_GLOSSARY,
    DecisionFacts,
    Explanation,
    FactorExplanation,
    unfaithful,
)
from tests.factories import FIXED_NOW

DOMAIN = Path(__file__).parents[3] / "src" / "orchestrator" / "domain"


@pytest.mark.parametrize(
    "module", ["scoring.py", "scoring_v2.py", "policy.py", "finalize.py", "pix_review.py"]
)
def test_glossary_covers_every_reason_code_the_engine_emits(module: str) -> None:
    source = (DOMAIN / module).read_text(encoding="utf-8")
    codes = set(re.findall(r'"([A-Z][A-Z0-9_]{3,})"', source))
    assert codes
    assert codes <= set(REASON_GLOSSARY), codes - set(REASON_GLOSSARY)


def _facts(codes: tuple[str, ...]) -> DecisionFacts:
    return DecisionFacts(
        decision_audit_id=UUID(int=1),
        event_id=UUID(int=2),
        decided_at=FIXED_NOW,
        use_case="login",
        channel="app",
        value_brl=None,
        outcome="step_up",
        required_assurance="substantial",
        selected_factor="otp_whatsapp",
        reason_codes=codes,
        glossary={c: REASON_GLOSSARY[c] for c in codes},
        score=60,
        confidence=1.0,
        degraded=False,
        policy_version="policy-v1",
        scorer_version="rules-v1",
        device=None,
        bureau=None,
    )


def _explanation(*codes: str) -> Explanation:
    return Explanation(
        summary="resumo",
        factors=tuple(FactorExplanation(reason_code=c, text="t") for c in codes),
        next_step="próximo",
    )


def test_faithful_explanation_covers_each_code_once() -> None:
    facts = _facts(("DEVICE_EMULATOR", "DEVICE_NEW"))
    assert unfaithful(_explanation("DEVICE_NEW", "DEVICE_EMULATOR"), facts) == []
    assert unfaithful(_explanation(), _facts(())) == []


def test_unfaithful_explanations_are_named() -> None:
    facts = _facts(("DEVICE_EMULATOR", "DEVICE_NEW"))
    assert unfaithful(_explanation("DEVICE_EMULATOR", "KYC_REJECTED"), facts) == [
        "codes not in the decision: KYC_REJECTED",
        "codes not explained: DEVICE_NEW",
    ]
    assert unfaithful(_explanation("DEVICE_EMULATOR", "DEVICE_NEW", "DEVICE_NEW"), facts) == [
        "codes explained more than once: DEVICE_NEW"
    ]


def test_model_answer_ignores_unknown_keys_but_needs_the_fields() -> None:
    parsed = Explanation.model_validate_json(
        '{"summary": "s", "next_step": "n", "factors": [], "confidence": 0.9}'
    )
    assert parsed.factors == ()
    with pytest.raises(ValueError):
        Explanation.model_validate_json('{"summary": "s"}')
