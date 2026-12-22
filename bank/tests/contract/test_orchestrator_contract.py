"""The bank's client against a committed snapshot of the orchestrator's OpenAPI (ADR-0052 §8).

The orchestrator's own suite fails when its API drifts from the snapshot
(``tests/unit/api/test_bank_contract_snapshot.py``), so this checks the bank against the
current contract without importing the orchestrator.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from bank_sim.domain.app_signals import AppSignals
from bank_sim.ports.orchestrator import ChallengeView, Decision, DecisionRequest, ReviewStatus

SNAPSHOT = json.loads((Path(__file__).parent / "orchestrator_openapi.json").read_text("utf-8"))
SCHEMAS: dict[str, Any] = SNAPSHOT["components"]["schemas"]
BANK = AppSignals.model_json_schema(mode="validation")
BANK_DEFS: dict[str, Any] = BANK.get("$defs", {})


def _resolve(node: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """The object or enum schema behind a property (``$ref``, ``anyOf`` with null)."""
    if "$ref" in node:
        return _resolve(defs[node["$ref"].rsplit("/", 1)[-1]], defs)
    for option in node.get("anyOf", ()):
        if option.get("type") != "null":
            return _resolve(option, defs)
    return node


def _shape(node: dict[str, Any], defs: dict[str, Any]) -> Any:
    """What matters of a schema for the contract: fields, enums, ranges and patterns."""
    node = _resolve(node, defs)
    if "properties" in node:
        return {
            "required": sorted(node.get("required", [])),
            "closed": node.get("additionalProperties") is False,
            "fields": {k: _shape(v, defs) for k, v in sorted(node["properties"].items())},
        }
    keep = ("enum", "const", "minimum", "maximum", "pattern", "type", "format")
    return {k: node[k] for k in keep if k in node}


def test_app_signals_match_the_orchestrator_exactly() -> None:
    theirs = _shape(SCHEMAS["AppSignals"], SCHEMAS)
    ours = _shape(BANK, BANK_DEFS)
    assert ours == theirs


def test_every_field_the_bank_sends_exists_and_every_required_one_is_sent() -> None:
    request = SCHEMAS["DecisionRequest"]
    sent = set(DecisionRequest.model_fields)
    assert sent <= set(request["properties"])
    assert set(request["required"]) - {"consumer_id"} <= sent
    assert request["additionalProperties"] is False


@pytest.mark.parametrize(
    ("model", "schema"),
    [
        (Decision, "DecisionResponse"),
        (ChallengeView, "ChallengeResponse"),
        (ReviewStatus, "ReviewStatusResponse"),
    ],
)
def test_every_field_the_bank_reads_is_answered(model: Any, schema: str) -> None:
    assert set(model.model_fields) <= set(SCHEMAS[schema]["properties"])


def test_the_operations_the_bank_calls_exist_with_an_idempotency_key() -> None:
    paths = SNAPSHOT["paths"]
    for path, method in (
        ("/v1/decisions", "post"),
        ("/v1/challenges/{challenge_id}/dispatch", "post"),
        ("/v1/challenges/{challenge_id}/attempts", "post"),
    ):
        headers = {p["name"] for p in paths[path][method]["parameters"] if p["in"] == "header"}
        assert "Idempotency-Key" in headers
    assert "get" in paths["/v1/challenges/{challenge_id}"]
    assert "get" in paths["/v1/decisions/{event_id}/review"]
    attempt = SCHEMAS["AttemptRequest"]["properties"]
    assert {"factor", "answer"} <= set(attempt)
