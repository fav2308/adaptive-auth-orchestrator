"""``POST /ops/search`` (ADR-0051, step C2): by CPF or case id. SYNTHETIC CPFs only."""

import asyncio
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient

from orchestrator.application.customer_search import CUSTOMER_SEARCH, CustomerSearch
from orchestrator.bootstrap import Runtime
from orchestrator.domain.cpf import format_cpf, synthetic_cpf
from orchestrator.main import create_app
from tests.unit.api.test_ops_workflows_api import ANALYST, FINOPS, _as, _held_pix, _runtime
from tests.unit.application.test_pix_limit import NEW

CPF = synthetic_cpf(21)


def _setup() -> tuple[TestClient, Runtime, str]:
    runtime = _runtime()
    held = _held_pix(runtime)  # two Pix of the same new account; the second one is held
    asyncio.run(runtime.identity.link(UUID(held), "pix-app", NEW, CPF))
    return TestClient(create_app(runtime)), runtime, held


def _search(client: TestClient, query: Any, operator: str = ANALYST) -> Any:
    return client.post("/ops/search", json={"query": query}, headers=_as(operator))


def _searches(runtime: Runtime) -> list[Any]:
    entries = asyncio.run(runtime.inspection.audit.read())
    return [e for e in entries if e.type == CUSTOMER_SEARCH]


def test_cpf_finds_the_customers_decisions_and_is_audited() -> None:
    client, runtime, held = _setup()
    response = _search(client, format_cpf(CPF))
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "cpf"
    assert body["masked_cpf"] == f"***.{CPF[3:6]}.{CPF[6:9]}-**"
    assert body["customers"] == 1
    hits = body["hits"]
    assert len(hits) == 2  # both Pix of the customer, newest first
    assert hits[0]["event_id"] == held
    assert hits[0]["pending_review"] is True
    assert hits[1]["pending_review"] is False
    assert hits[0]["outcome"] == "manual_review"
    # Neither the CPF nor the pseudonymous subject leaves the API.
    assert CPF not in response.text and format_cpf(CPF) not in response.text
    assert NEW not in response.text

    (entry,) = _searches(runtime)
    assert entry.payload["operator_id"] == ANALYST
    assert entry.payload["customers"] == 1
    assert entry.payload["hits"] == 2
    assert entry.payload["cpf_index"] == runtime.identity.index_of(CPF)
    assert CPF not in str(entry.payload)


def test_a_cpf_nobody_sent_finds_nothing_but_is_still_audited() -> None:
    client, runtime, _ = _setup()
    body = _search(client, synthetic_cpf(22)).json()
    assert (body["kind"], body["customers"], body["hits"]) == ("cpf", 0, [])
    assert len(_searches(runtime)) == 1


def test_invalid_cpf_and_unrecognized_queries_search_nothing() -> None:
    client, runtime, _ = _setup()
    assert _search(client, "123.456.789-10").json()["kind"] == "invalid_cpf"
    for query in ("zz-top", "abc", "Maria", "--------"):
        assert _search(client, query).json() == {
            "kind": "unrecognized",
            "masked_cpf": None,
            "customers": 0,
            "hits": [],
        }
    assert _searches(runtime) == []


def test_case_id_or_its_start_finds_the_case() -> None:
    client, runtime, held = _setup()
    for query in (held, held[:8], held[:8].upper(), held[:13]):
        body = _search(client, query).json()
        assert body["kind"] == "case", query
        assert [h["event_id"] for h in body["hits"]] == [held]
        assert body["hits"][0]["pending_review"] is True
    other = "0000" if not held.startswith("0000") else "ffff"
    assert _search(client, other).json() == {**_search(client, other).json(), "hits": []}
    assert _searches(runtime) == []  # a case id is not personal data: not audited


def test_only_analysts_search() -> None:
    client, _, _ = _setup()
    assert _search(client, CPF, operator=FINOPS).status_code == 403
    assert client.post("/ops/search", json={"query": CPF}).status_code == 401


def test_bad_bodies_are_422_without_echo() -> None:
    client, _, _ = _setup()
    wrong_type = _search(client, int(CPF))
    assert wrong_type.status_code == 422
    assert CPF not in wrong_type.text
    extra = client.post("/ops/search", json={"query": CPF, "cpf": CPF}, headers=_as(ANALYST))
    assert extra.status_code == 422
    too_many = client.post("/ops/search", json={"query": CPF, "limit": 101}, headers=_as(ANALYST))
    assert too_many.status_code == 422


async def test_without_a_review_store_nothing_is_pending() -> None:
    runtime = _runtime()
    held = await _held_async(runtime)
    search = CustomerSearch(audit=runtime.inspection.audit, identity=runtime.identity)
    result = await search.search(ANALYST, held[:8])
    assert [h.pending_review for h in result.hits] == [False]


async def _held_async(runtime: Runtime) -> str:
    from tests.unit.application.test_pix_limit import _decide, _pix

    await _decide(runtime, _pix("2000.00"))
    event = _pix("1500.00")
    await _decide(runtime, event)
    return str(event.event_id)


# -- the case screen shows the CPF masked (step C3) -------------------------------------------
def test_case_detail_shows_the_masked_cpf_only() -> None:
    client, _, held = _setup()
    response = client.get(f"/ops/reviews/{held}", headers=_as(ANALYST))
    assert response.status_code == 200
    assert response.json()["masked_cpf"] == f"***.{CPF[3:6]}.{CPF[6:9]}-**"
    assert CPF not in response.text and format_cpf(CPF) not in response.text


def test_case_detail_without_a_cpf_has_none() -> None:
    runtime = _runtime()
    held = _held_pix(runtime)
    client = TestClient(create_app(runtime))
    assert client.get(f"/ops/reviews/{held}", headers=_as(ANALYST)).json()["masked_cpf"] is None
