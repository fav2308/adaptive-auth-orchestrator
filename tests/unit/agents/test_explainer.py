"""Decision explainer: faithful, cached, billed to the owner, never a new decision."""

import json
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.agents.explainer import (
    DecisionExplainer,
    DecisionNotFoundError,
    ExplanationService,
    ExplanationUnavailableError,
    template_answer,
)
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.domain.agents import RunStatus
from orchestrator.domain.enums import Channel, CostCategory, UseCase
from orchestrator.domain.llm import LlmRequest
from tests.factories import FIXED_NOW, make_context, make_event

SETTINGS = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)


class Env:
    def __init__(self, llm: FakeLlm) -> None:
        self.llm = llm
        self.runtime = build_runtime(SETTINGS, llm=llm)
        service = self.runtime.explanations
        assert service is not None
        self.service: ExplanationService = service

    async def decide(self, event_id: UUID | None = None, **overrides: Any) -> UUID:
        data: dict[str, Any] = {"device_id": "dev-demo-emulator", "channel": Channel.APP}
        data.update(overrides)
        event = make_event(event_id=event_id or uuid4(), idempotency_key=str(uuid4()), **data)
        await self.runtime.decisions.decide(event)
        return event.event_id


async def test_explains_the_recorded_decision_and_caches_it() -> None:
    env = Env(FakeLlm(template_answer))
    event_id = await env.decide()
    view = await env.service.explain("cards-app", event_id)
    assert not view.cached
    assert view.audience == "internal"
    assert [f.reason_code for f in view.explanation.factors] == ["DEVICE_EMULATOR"]
    assert "step_up" in view.explanation.summary
    # The model saw the decision's facts, masked and minimal: no subject or device id.
    (request,) = env.llm.requests
    assert request.effort == "low"
    sent = request.messages[0].content.text
    assert "DEVICE_EMULATOR" in sent
    assert "subj-synthetic-0001" not in sent
    assert "dev-demo-emulator" not in sent
    # Billed to the owner of the decision, under the run.
    costs = await env.runtime.inspection.costs.for_event(view.run_id)
    assert {c.category for c in costs} == {CostCategory.LLM}
    assert {c.context.cost_center for c in costs} == {"CC-4120"}

    again = await env.service.explain("cards-app", event_id)
    assert again.cached
    assert again.run_id == view.run_id
    assert again.explanation == view.explanation
    assert len(env.llm.requests) == 1


async def test_a_new_decision_for_the_event_gets_its_own_explanation() -> None:
    env = Env(FakeLlm(template_answer))
    event_id = await env.decide()
    first = await env.service.explain("cards-app", event_id)
    await env.decide(event_id=event_id, device_id="dev-synthetic-0001")
    second = await env.service.explain("cards-app", event_id)
    assert not second.cached
    assert second.decision_audit_id != first.decision_audit_id
    assert second.explanation.factors == ()


async def test_a_new_explainer_version_regenerates() -> None:
    env = Env(FakeLlm(template_answer))
    event_id = await env.decide()
    await env.service.explain("cards-app", event_id)
    env.service.agent = DecisionExplainer(version="2")
    view = await env.service.explain("cards-app", event_id)
    assert not view.cached
    assert view.agent_version == "2"


async def test_another_consumers_event_is_not_found() -> None:
    env = Env(FakeLlm(template_answer))
    event_id = await env.decide()
    with pytest.raises(DecisionNotFoundError):
        await env.service.explain("pix-app", event_id)
    with pytest.raises(DecisionNotFoundError):
        await env.service.explain("cards-app", uuid4())
    assert env.llm.requests == []


def _inventing(request: LlmRequest) -> str:
    data = json.loads(template_answer(request))
    data["factors"].append({"reason_code": "KYC_REJECTED", "text": "inventado"})
    return json.dumps(data)


@pytest.mark.parametrize(
    ("llm", "status"),
    [
        (FakeLlm(_inventing), RunStatus.FAILED),
        (FakeLlm(lambda _r: "sem json"), RunStatus.FAILED),
        (FakeLlm(refuse=True), RunStatus.REFUSED),
    ],
)
async def test_unfaithful_or_missing_answer_is_unavailable_and_not_cached(
    llm: FakeLlm, status: RunStatus
) -> None:
    env = Env(llm)
    event_id = await env.decide()
    with pytest.raises(ExplanationUnavailableError) as raised:
        await env.service.explain("cards-app", event_id)
    assert raised.value.status is status
    store = env.service.store
    run = await store.run(raised.value.run_id)
    assert run is not None
    assert run.status is status
    assert await store.proposals(raised.value.run_id) == ()
    # Nothing cached: a second request tries again.
    with pytest.raises(ExplanationUnavailableError):
        await env.service.explain("cards-app", event_id)
    assert len(llm.requests) == 2


async def test_explaining_never_adds_a_decision() -> None:
    env = Env(FakeLlm(template_answer))
    event_id = await env.decide()
    await env.service.explain("cards-app", event_id)
    entries = await env.runtime.inspection.audit.for_event(event_id)
    assert [e.type for e in entries] == ["decision"]


async def test_high_value_pix_facts_carry_the_amount() -> None:
    env = Env(FakeLlm(template_answer))
    event_id = await env.decide(
        context=make_context(
            consumer_id="pix-app",
            cost_center="CC-3300",
            business_unit="payments",
            use_case=UseCase.PIX,
        ),
        value_brl=Decimal("9000.00"),
        timestamp=FIXED_NOW,
    )
    view = await env.service.explain("pix-app", event_id)
    sent = env.llm.requests[0].messages[0].content.text
    assert '"value_brl": "9000.00"' in sent
    assert "HIGH_VALUE_TRANSACTION" in {f.reason_code for f in view.explanation.factors}
