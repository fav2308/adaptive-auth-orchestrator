"""The bank backend's snapshot of this API is current (ADR-0052 §8, step 5.3).

``bank/`` never imports the orchestrator: it checks its client against a committed subset
of this OpenAPI (``bank/tests/contract/orchestrator_openapi.json``). This test fails when the
subset changes, so the bank's contract test never runs against a stale copy. To refresh it
after a deliberate API change: ``AAO_UPDATE_BANK_SNAPSHOT=1 pytest`` on this file, then run
the bank's tests.
"""

import json
import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.main import create_app

SNAPSHOT = Path(__file__).parents[3] / "bank" / "tests" / "contract" / "orchestrator_openapi.json"

#: The operations the bank calls.
BANK_OPERATIONS: tuple[tuple[str, str], ...] = (
    ("/v1/decisions", "post"),
    ("/v1/decisions/{event_id}/review", "get"),
    ("/v1/challenges/{challenge_id}", "get"),
    ("/v1/challenges/{challenge_id}/dispatch", "post"),
    ("/v1/challenges/{challenge_id}/attempts", "post"),
)


def _refs(node: Any) -> set[str]:
    if isinstance(node, dict):
        found = {node["$ref"].rsplit("/", 1)[-1]} if "$ref" in node else set()
        for value in node.values():
            found |= _refs(value)
        return found
    if isinstance(node, list):
        return set().union(*(_refs(v) for v in node)) if node else set()
    return set()


def bank_subset(schema: dict[str, Any]) -> dict[str, Any]:
    """The bank's operations and every schema they reach, without descriptions' drift."""
    paths: dict[str, Any] = {}
    for path, method in BANK_OPERATIONS:
        paths.setdefault(path, {})[method] = schema["paths"][path][method]
    components = schema["components"]["schemas"]
    wanted, seen = _refs(paths), set()
    while wanted - seen:
        name = sorted(wanted - seen)[0]
        seen.add(name)
        wanted |= _refs(components[name])
    return {
        "openapi": schema["openapi"],
        "paths": paths,
        "components": {"schemas": {name: components[name] for name in sorted(seen)}},
    }


def test_the_bank_snapshot_matches_this_api() -> None:
    client = TestClient(create_app(build_runtime(Settings())))
    current = bank_subset(client.get("/openapi.json").json())
    rendered = json.dumps(current, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if os.environ.get("AAO_UPDATE_BANK_SNAPSHOT") == "1":
        SNAPSHOT.write_text(rendered, encoding="utf-8")
    assert SNAPSHOT.read_text(encoding="utf-8") == rendered, (
        "the orchestrator API the bank uses changed: refresh the snapshot "
        "(AAO_UPDATE_BANK_SNAPSHOT=1) and run the bank's contract test"
    )
