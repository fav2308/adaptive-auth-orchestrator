"""Step 5.8b (ADR-0052): the audit marker's ``sections`` read back, in memory.

- the trace (``GET /ops/decisions/{event_id}/trace``) shows which sections the app sent, the
  location permission and the network kind, and never a value;
- the lake row and the explainer's facts (the LLM path) do not gain the sections.

SYNTHETIC data only.
"""

from typing import Any

from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_OPERATOR_KEYS
from orchestrator.agents.explainer import facts_message
from orchestrator.application.lake_export import decision_row
from orchestrator.bootstrap import Runtime
from orchestrator.domain.explanation import DecisionFacts
from tests.unit.api.test_app_signals_api import _body, _entry, _post, client, runtime
from tests.unit.domain.test_app_signals import GEOHASH, WIFI_HASH, signals

__all__ = ["client", "runtime"]  # pytest fixtures, re-used


def _trace(client: TestClient, event_id: str) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {DEMO_OPERATOR_KEYS['analyst-demo'][1]}"}
    response = client.get(f"/ops/decisions/{event_id}/trace", headers=headers)
    assert response.status_code == 200, response.text
    for leaked in (GEOHASH, WIFI_HASH, "wifi:", "interval_", "app_version", "1.0.0"):
        assert leaked not in response.text, leaked
    body: dict[str, Any] = response.json()
    return body


def test_the_trace_shows_the_sections_sent(client: TestClient) -> None:
    sparse = signals(geo={"geohash": None, "permission": "unavailable"}, touch=None)
    sparse["network"] = {"kind": "cellular"}
    del sparse["device"]
    body = _body(app_signals=sparse)
    assert _post(client, body).status_code == 200
    assert _trace(client, body["event_id"])["app_signals"]["sections"] == {
        "device": "absent",
        "location": "present",
        "network": "present",
        "typing": "present",
        "touch": "absent",
        "location_permission": "unavailable",
        "network_kind": "cellular",
    }


def test_an_older_row_without_sections_reads_as_not_recorded(
    client: TestClient, runtime: Runtime
) -> None:
    body = _body()
    assert _post(client, body).status_code == 200
    entry = _entry(runtime, body["event_id"])
    # The audit is append-only: simulate a row written before 5.8b in the in-memory log only.
    del entry.payload["app_signals"]["sections"]
    app = _trace(client, body["event_id"])["app_signals"]
    assert app is not None and app["source"] == "device"
    assert app["sections"] is None


def test_lake_row_and_llm_facts_do_not_gain_the_sections(
    client: TestClient, runtime: Runtime
) -> None:
    body = _body(app_signals=signals(source="scenario", scenario="new_wifi"))
    assert _post(client, body).status_code == 200
    entry = _entry(runtime, body["event_id"])
    assert "sections" in entry.payload["app_signals"]
    row = decision_row(entry)
    assert not any("section" in key or "permission" in key for key in row)
    facts = DecisionFacts.from_audit(entry.audit_id, entry.timestamp, entry.payload)
    assert facts.app_scenario == "new_wifi"
    message = facts_message(facts).text
    for absent in ("sections", "present", "location_permission", "network_kind", GEOHASH):
        assert absent not in message, absent
