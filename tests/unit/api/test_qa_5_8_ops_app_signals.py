"""QA of step 5.8 (ADR-0052 5.8 notes): the operator API's app signals. SYNTHETIC data only.

- the ``origin`` filter combined with the other filters and with pagination (in memory);
- 422 on any value but ``app``/``scenario``/``other``;
- no signal value (geohash, cell, ``wifi:`` id, hash, cadence) in any ops body the dashboard
  reads for these decisions: the list (every origin), the trace, the queue, the case and its
  history;
- the 8 app reason codes all have a pt-BR glossary entry that matches ``app_rules.py``.
"""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.demo_profiles import DEMO_OPERATOR_KEYS
from orchestrator.adapters.policy_registry_memory import InMemoryPolicyRegistry
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.domain.app_rules import APP_REASON_CODES
from orchestrator.domain.explanation import REASON_GLOSSARY
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.main import create_app
from tests.factories import FIXED_NOW
from tests.unit.api.test_app_signals_api import _body, _post
from tests.unit.application.test_pix_limit import NEW, POLICY_V4
from tests.unit.domain.test_app_signals import GEOHASH, WIFI_HASH, signals

LEAKS = (GEOHASH, WIFI_HASH, "wifi:", "-23.5", "-46.6", "cadence_z", "interval_", "networks_90d")


@pytest.fixture(scope="module")
def seeded() -> tuple[TestClient, dict[str, list[str]]]:
    runtime = build_runtime(
        Settings(
            sim_device_latency_ms=0,
            sim_bureau_latency_ms=0,
            demo_scenarios=True,
            shadow_scoring=True,
        ),
        # policy-v4 holds a new account's Pix over its 24h limit: cases to read back.
        policies=InMemoryPolicyRegistry(PolicySet(active=POLICY_V4)),
    )
    runtime.decisions.clock = lambda: FIXED_NOW
    client = TestClient(create_app(runtime))
    ids: dict[str, list[str]] = {"app": [], "scenario": [], "other": []}
    for use_case, extra in (
        ("login", {}),
        ("pix", {"value_brl": "2000.00", "subject_id": NEW}),
        ("pix", {"value_brl": "1500.00", "subject_id": NEW}),
        ("credit_request", {}),
    ):
        for origin in ("app", "scenario", "other"):
            body = _body(use_case=use_case, **extra)
            if origin == "scenario":
                body["app_signals"] = signals(source="scenario", scenario="travel")
            elif origin == "other":
                del body["app_signals"]
            response = _post(client, body)
            assert response.status_code == 200, response.text
            ids[origin].append(body["event_id"])
    asyncio.run(runtime.decisions.settle())
    return client, ids


def _operator() -> dict[str, str]:
    return {"Authorization": f"Bearer {DEMO_OPERATOR_KEYS['analyst-demo'][1]}"}


def _page(client: TestClient, query: str) -> dict[str, Any]:
    response = client.get(f"/ops/decisions?{query}", headers=_operator())
    assert response.status_code == 200, response.text
    for leaked in LEAKS:
        assert leaked not in response.text, (query, leaked)
    page: dict[str, Any] = response.json()
    return page


@pytest.mark.parametrize("origin", ["app", "scenario", "other"])
def test_origin_combines_with_use_case_and_pages(
    seeded: tuple[TestClient, dict[str, list[str]]], origin: str
) -> None:
    client, ids = seeded
    everything = [i["event_id"] for i in _page(client, f"origin={origin}&limit=200")["items"]]
    assert sorted(everything) == sorted(ids[origin])
    pix = _page(client, f"origin={origin}&use_case=pix")["items"]
    assert [i["use_case"] for i in pix] == ["pix", "pix"]
    held = _page(client, f"origin={origin}&outcome=manual_review")["items"]
    assert held and {i["outcome"] for i in held} == {"manual_review"}
    assert {i["event_id"] for i in held} <= set(ids[origin])
    # Pagination: one row per page, walking back with next_before, same set, newest first.
    walked: list[str] = []
    query = f"origin={origin}&limit=1"
    while True:
        page = _page(client, query)
        walked += [i["event_id"] for i in page["items"]]
        if page["next_before"] is None:
            break
        query = f"origin={origin}&limit=1&before={page['next_before']}"
    assert walked == everything


@pytest.mark.parametrize("bad", ["APP", "Scenario", "device", "", "app,scenario", "null"])
def test_origin_rejects_anything_else(
    seeded: tuple[TestClient, dict[str, list[str]]], bad: str
) -> None:
    client, _ = seeded
    response = client.get(f"/ops/decisions?origin={bad}", headers=_operator())
    assert response.status_code == 422, (bad, response.status_code)
    assert "origin" in response.text


def test_origin_needs_an_operator(seeded: tuple[TestClient, dict[str, list[str]]]) -> None:
    client, _ = seeded
    assert client.get("/ops/decisions?origin=scenario").status_code == 401


def test_no_signal_value_in_any_ops_body(seeded: tuple[TestClient, dict[str, list[str]]]) -> None:
    client, ids = seeded
    bodies: list[str] = []
    for event_id in (*ids["app"], *ids["scenario"]):
        trace = client.get(f"/ops/decisions/{event_id}/trace", headers=_operator())
        assert trace.status_code == 200
        assert trace.json()["app_signals"] is not None
        bodies.append(trace.text)
    for event_id in ids["other"]:
        trace = client.get(f"/ops/decisions/{event_id}/trace", headers=_operator())
        assert trace.json()["app_signals"] is None
    queue = client.get("/ops/reviews?limit=200", headers=_operator())
    assert queue.status_code == 200
    bodies.append(queue.text)
    held = {c["event_id"] for c in queue.json()}
    assert held & set(ids["scenario"]) and held & set(ids["app"]), "no app case to check"
    for case in queue.json():
        detail = client.get(f"/ops/reviews/{case['event_id']}", headers=_operator())
        history = client.get(f"/ops/reviews/{case['event_id']}/history", headers=_operator())
        demo = "travel" if case["event_id"] in ids["scenario"] else None
        assert detail.json()["facts"]["app_scenario"] == demo  # the case's DEMO badge (§3)
        bodies += [detail.text, history.text]
    for body in bodies:
        for leaked in LEAKS:
            assert leaked not in body, leaked


def test_every_app_code_has_a_pt_br_glossary_entry_true_to_the_rules() -> None:
    assert set(APP_REASON_CODES) <= set(REASON_GLOSSARY)
    for code in ("APP_DEVICE_EMULATOR", "APP_DEVICE_ROOTED"):
        assert "autodeclarado" in REASON_GLOSSARY[code]
        assert "não substitui o provedor" in REASON_GLOSSARY[code]
    assert "orquestrador" in REASON_GLOSSARY["PIX_VELOCITY_1H"]
    assert "última hora" in REASON_GLOSSARY["PIX_VELOCITY_1H"]
    assert "senha" in REASON_GLOSSARY["TYPING_PASTED_CREDENTIAL"]
    assert "90 dias" in REASON_GLOSSARY["WIFI_NEW_NETWORK"]
