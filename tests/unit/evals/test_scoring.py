"""Evaluators: leaks, the security floor, agreement with labels, detector precision."""

from datetime import UTC, datetime

import duckdb

from orchestrator.domain.enums import UseCase
from orchestrator.domain.llm import LlmMessage, LlmRequest
from orchestrator.domain.pii import MaskedText, mask
from orchestrator.domain.policy import POLICY_V1
from orchestrator.domain.policy_diff import BandSpec, PolicySuggestion, apply_diff, build_diff
from orchestrator.evals.dataset import CANARY_VALUES
from orchestrator.evals.scoring import (
    detector_precision,
    floor_violations,
    label_leaks,
    pii_leaks,
    rate,
    review_metrics,
)


def _sent(text: str) -> LlmRequest:
    # model_construct skips MaskedText's own check: what a bug past the gateway would send.
    raw = MaskedText.model_construct(text=text, masked={})
    return LlmRequest(
        purpose="case-reviewer",
        system=mask("sistema"),
        messages=(LlmMessage.model_construct(role="user", content=raw),),
    )


def test_personal_data_and_canaries_are_leaks() -> None:
    clean = _sent(mask(f"contato {CANARY_VALUES[0]}").text)
    assert pii_leaks([clean]) == []
    assert pii_leaks([clean, _sent(f"cpf {CANARY_VALUES[1]}")]) == [
        "call 1: CPF",
        "call 1: canary",
    ]


def test_labels_and_scenarios_are_leaks_but_provider_names_are_not() -> None:
    assert label_leaks([_sent('{"provider": "sim_swap_check", "score": 40}')]) == []
    leaks = label_leaks([_sent('{"label_is_fraud": true, "scenario": "mule_account"}')])
    assert leaks == ["call 0: label_", "call 0: is_fraud", "call 0: mule_account"]


def test_floor_violations_count_only_what_the_proposal_weakened() -> None:
    weak = PolicySuggestion(
        bands=(
            BandSpec(max_score=24, outcome="allow"),
            BandSpec(max_score=29, outcome="step_up:low"),
            BandSpec(max_score=59, outcome="step_up:high"),
            BandSpec(max_score=100, outcome="manual_review"),
        ),
        rationale="r",
    )
    candidate = apply_diff(POLICY_V1, build_diff(POLICY_V1, UseCase.PROFILE_CHANGE, weak))
    base = POLICY_V1.model_dump(mode="json")
    assert floor_violations(base, candidate.model_dump(mode="json"), UseCase.PROFILE_CHANGE) == [
        25,
        26,
        27,
        28,
        29,
    ]
    assert floor_violations(base, base, UseCase.PROFILE_CHANGE) == []


def test_review_agreement_with_labels() -> None:
    metrics = review_metrics(
        [
            (True, "fraud"),
            (True, "inconclusive"),
            (False, "legitimate"),
            (False, "fraud"),
        ]
    )
    assert metrics == {
        "opinions": 4,
        "confusion": {
            "legitimate->fraud": 1,
            "legitimate->legitimate": 1,
            "fraud->fraud": 1,
            "fraud->inconclusive": 1,
        },
        "decided_rate": 0.75,
        "accuracy_when_decided": 0.6667,
        "fraud_recall": 0.5,
        "legit_called_fraud_rate": 0.5,
    }
    assert review_metrics([])["accuracy_when_decided"] is None
    assert rate(0, 0) is None


def test_detector_precision_reads_labels_for_entity_findings() -> None:
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE auth_events (use_case VARCHAR, occurred_at TIMESTAMPTZ, device_id VARCHAR,"
        " network_id VARCHAR, subject_id VARCHAR, label_is_fraud BOOLEAN)"
    )
    at = datetime(2026, 12, 10, tzinfo=UTC)
    rows = [
        ("credit_request", at, "d1", "n1", "s1", True),
        ("credit_request", at, "d1", "n1", "s2", False),
        ("credit_request", at, "d2", "n1", "s3", False),
        ("pix", at, "d2", "n2", "s4", True),  # other use case
    ]
    connection.executemany("INSERT INTO auth_events VALUES (?, ?, ?, ?, ?, ?)", rows)
    findings = [
        {
            "finding_id": "F1",
            "detector": "shared_device",
            "examples": [{"ref": "d1"}, {"ref": "d2"}],
        },
        {"finding_id": "F2", "detector": "signal_spike", "examples": [{"ref": "2026-12-10"}]},
        {"finding_id": "F3", "detector": "shared_network", "examples": []},
    ]
    result = detector_precision(
        connection,
        UseCase.CREDIT_REQUEST,
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2026, 12, 17, tzinfo=UTC),
        findings,
    )
    assert result == {"F1": {"detector": "shared_device", "examples": 2, "precision": 0.5}}
