"""Policy optimizer: bounded diffs, backtested, submitted as drafts only, never activated."""

import json
from collections.abc import Callable, Mapping
from typing import Any

import pytest
from pydantic import JsonValue

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMERS,
    InMemoryConsumerRegistry,
    synthetic_registry,
)
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.policy_registry_memory import (
    InMemoryPolicyRepository,
    synthetic_policies,
)
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.agents.policy_optimizer import (
    AGENT,
    KIND,
    OptimizationUnavailableError,
    PolicyNotFoundError,
    PolicyOptimizerService,
    gate,
    subject_ref,
    template_suggestion,
)
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import AgentTool, BacktestWindow, backtest_tools
from orchestrator.application.backtest import SCORERS, Backtester
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import fake_answer
from orchestrator.domain.agents import RunStatus, RunTrigger
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.llm import LlmMessage, LlmRequest
from orchestrator.domain.pii import mask
from orchestrator.domain.policy_lifecycle import PolicyStatus
from tests.factories import FIXED_NOW
from tests.unit.application.test_backtest import END, ITEMS, START, _Source

Script = Callable[[LlmRequest], str]


class Env:
    def __init__(
        self,
        script: Script = template_suggestion,
        *,
        tools: dict[str, AgentTool] | None = None,
        consumers: InMemoryConsumerRegistry | None = None,
        refuse: bool = False,
    ) -> None:
        self.llm = FakeLlm(script, refuse=refuse)
        self.audit, self.costs = InMemoryAuditLog(), InMemoryCostLedger()
        journal = InMemoryDecisionJournal(self.audit, self.costs)
        self.consumers = consumers or synthetic_registry()
        self.store = InMemoryAgentStore(self.audit)
        self.repo = InMemoryPolicyRepository()
        backtester = Backtester(_Source(ITEMS), SYNTHETIC_CONSUMERS, synthetic_price_catalog())
        window = BacktestWindow(start=START, end=END, priced_at=FIXED_NOW)
        gateway = LlmGateway(
            client=self.llm,
            consumers=self.consumers,
            prices=synthetic_price_catalog(),
            journal=journal,
        )
        runner = AgentRunner(
            gateway=gateway,
            store=self.store,
            tools=tools or backtest_tools(backtester, SCORERS["rules-v1"], window),
            clock=lambda: FIXED_NOW,
        )
        self.service = PolicyOptimizerService(
            drafts=self.repo, consumers=self.consumers, runner=runner, clock=lambda: FIXED_NOW
        )

    async def seed(self, *, activate: bool = True) -> None:
        for policy in synthetic_policies():
            await self.repo.register(policy, "ops", FIXED_NOW)
        if activate:
            await self.repo.transition("policy-v1", PolicyStatus.ACTIVE, "ops", FIXED_NOW)


async def test_proposes_backtests_and_registers_a_draft_never_more() -> None:
    env = Env()
    await env.seed()
    result = await env.service.optimize(UseCase.LOGIN, requested_by="analyst-01")

    assert result.base_version == "policy-v1"
    assert result.candidate.version.startswith("policy-v1-opt-")
    assert result.registered is True and result.submitted
    assert result.regressions == ()
    assert result.diff["changed_scores"] == 5
    assert result.diff["stricter_scores"] == 5
    assert result.baseline["policy_version"] == "policy-v1"
    assert result.metrics["policy_version"] == result.candidate.version
    assert result.metrics["use_case"]["events"] == result.baseline["use_case"]["events"]
    # A draft, registered by the agent; v1 is still the active policy.
    statuses = env.repo.statuses()
    assert statuses[result.candidate.version] is PolicyStatus.DRAFT
    assert statuses["policy-v1"] is PolicyStatus.ACTIVE
    last = (await env.repo.history())[-1]
    assert (last.version, last.to_status, last.approved_by) == (
        result.candidate.version,
        PolicyStatus.DRAFT,
        AGENT,
    )

    # One high-effort call that saw bands, the floor and aggregates: no event or id.
    (request,) = env.llm.requests
    assert (request.purpose, request.effort) == (AGENT, "high")
    sent = json.loads(request.messages[0].content.text)
    assert sent["use_case"] == "login"
    assert sent["security_floor"]["min_assurance"] == "none"
    assert sent["backtest"]["use_case"]["events"] == result.baseline["use_case"]["events"]
    text = request.messages[0].content.text
    assert "subj-a" not in text and "dev-a" not in text and "label" not in text

    # The run is billed to risk-platform and keeps the proposal.
    run = await env.store.run(result.run_id)
    assert run is not None
    assert run.status is RunStatus.COMPLETED
    assert (run.context.consumer_id, run.context.use_case) == ("risk-platform", UseCase.LOGIN)
    assert run.subject_ref == subject_ref("policy-v1", UseCase.LOGIN)
    assert run.usage.tool_calls == 2
    costs = await env.costs.for_event(result.run_id)
    assert costs and {c.category for c in costs} == {CostCategory.LLM}
    assert {c.context.cost_center for c in costs} == {"CC-9100"}
    (proposal,) = await env.store.proposals(result.run_id)
    assert proposal.kind == KIND
    assert proposal.payload["gate"] == {"passed": True, "regressions": []}

    # The same suggestion again: same content, same label, nothing new registered.
    again = await env.service.optimize(
        UseCase.LOGIN, requested_by="scheduler", trigger=RunTrigger.SCHEDULED
    )
    assert again.candidate.version == result.candidate.version
    assert again.registered is False
    assert len(env.repo.statuses()) == len(statuses)


async def test_rejected_suggestion_is_retried_once_with_the_violations() -> None:
    def script(request: LlmRequest) -> str:
        if len(request.messages) == 1:
            data = json.loads(template_suggestion(request))
            data["bands"] = [{"max_score": 100, "outcome": "allow"}]
            return json.dumps(data)
        return template_suggestion(request)

    env = Env(script)
    await env.seed()
    result = await env.service.optimize(UseCase.PROFILE_CHANGE, requested_by="analyst-01")
    assert result.registered is True
    _first, second = env.llm.requests
    assert len(second.messages) == 3
    retry = json.loads(second.messages[-1].content.text)
    assert retry["retry"] is True
    assert any("strictness ranks" in v for v in retry["rejected"])
    # Profile change floor is substantial: the template asks for it.
    assert result.diff["after"][1] == {"max_score": 29, "outcome": "step_up:substantial"}
    (proposal,) = await env.store.proposals(result.run_id)
    assert proposal.payload["attempts"] == 2


@pytest.mark.parametrize(
    ("script", "status", "error"),
    [
        (
            lambda _r: json.dumps(
                {"bands": [{"max_score": 100, "outcome": "deny"}], "rationale": "r"}
            ),
            RunStatus.FAILED,
            "suggestion rejected",
        ),
        (lambda _r: "sem json", RunStatus.FAILED, "no JSON"),
    ],
)
async def test_unusable_answers_fail_the_run_and_register_nothing(
    script: Script, status: RunStatus, error: str
) -> None:
    env = Env(script)
    await env.seed()
    with pytest.raises(OptimizationUnavailableError, match=error) as caught:
        await env.service.optimize(UseCase.LOGIN, requested_by="analyst-01")
    assert caught.value.status is status
    assert await env.store.proposals(caught.value.run_id) == ()
    assert set(env.repo.statuses()) == {
        "policy-v1",
        "policy-v2",
        "policy-v3",
        "policy-v4",
        "policy-v5",
    }


async def test_refusal_is_recorded() -> None:
    env = Env(refuse=True)
    await env.seed()
    with pytest.raises(OptimizationUnavailableError) as caught:
        await env.service.optimize(UseCase.PIX, requested_by="analyst-01")
    assert caught.value.status is RunStatus.REFUSED


async def test_a_security_regression_is_proposed_but_not_submitted() -> None:
    calls: list[str] = []

    def metrics(rate: float, allowed: str) -> dict[str, JsonValue]:
        return {
            "fraud_stop_rate": rate,
            "attack_stop_rate": None,
            "fraud_intercept_rate": rate,
            "attack_intercept_rate": None,
            "fraud_value_allowed_brl": allowed,
            "fraud_value_unstopped_brl": allowed,
            "events": 10,
        }

    async def backtest(policy: Mapping[str, Any], use_case: str) -> JsonValue:
        calls.append(str(policy["version"]))
        worse = len(calls) > 1
        segment = metrics(0.4 if worse else 0.5, "90.00" if worse else "10.00")
        return {
            "policy_version": policy["version"],
            "scorer_version": "rules-v1",
            "start": START.isoformat(),
            "end": END.isoformat(),
            "overall": segment,
            "use_case": None if worse else segment,
        }

    env = Env(tools={"backtest": AgentTool("backtest", "scripted", backtest)})
    await env.seed()
    result = await env.service.optimize(UseCase.LOGIN, requested_by="analyst-01")
    assert result.registered is None and not result.submitted
    assert result.regressions == (
        "overall.fraud_stop_rate: 0.5 -> 0.4",
        "overall.fraud_intercept_rate: 0.5 -> 0.4",
        "overall.fraud_value_allowed_brl: 10.00 -> 90.00",
        "overall.fraud_value_unstopped_brl: 10.00 -> 90.00",
    )
    assert result.candidate.version not in env.repo.statuses()
    (proposal,) = await env.store.proposals(result.run_id)
    assert proposal.payload["gate"]["passed"] is False


def test_gate_treats_missing_rates() -> None:
    def seg(rate: float | None) -> dict[str, Any]:
        return {
            "fraud_stop_rate": 0.5,
            "attack_stop_rate": 0.5,
            "fraud_intercept_rate": rate,
            "attack_intercept_rate": rate,
            "fraud_value_allowed_brl": "0.00",
            "fraud_value_unstopped_brl": "0.00",
        }

    assert gate({"overall": seg(None)}, {"overall": seg(None)}) == []
    assert gate({"overall": seg(0.5)}, {"overall": seg(0.6)}) == []
    assert gate({"overall": seg(0.5)}, {"overall": seg(None)}) == [
        "overall.fraud_intercept_rate: 0.5 -> None",
        "overall.attack_intercept_rate: 0.5 -> None",
    ]


async def test_base_version_and_missing_policies() -> None:
    env = Env()
    with pytest.raises(PolicyNotFoundError, match="no active policy"):
        await env.service.optimize(UseCase.LOGIN, requested_by="analyst-01")
    await env.seed(activate=False)
    with pytest.raises(PolicyNotFoundError, match="no active policy"):
        await env.service.optimize(UseCase.LOGIN, requested_by="analyst-01")
    with pytest.raises(PolicyNotFoundError, match="'policy-x' is not registered"):
        await env.service.optimize(UseCase.LOGIN, requested_by="a", base_version="policy-x")
    # policy-v2 login: allow up to 19, so the template splits 15/19.
    result = await env.service.optimize(
        UseCase.LOGIN, requested_by="analyst-01", base_version="policy-v2"
    )
    assert result.base_version == "policy-v2"
    assert result.diff["after"][:2] == [
        {"max_score": 14, "outcome": "allow"},
        {"max_score": 19, "outcome": "step_up:low"},
    ]
    assert env.repo.statuses()["policy-v2"] is PolicyStatus.DRAFT


async def test_needs_the_internal_consumer() -> None:
    others = [c for c in SYNTHETIC_CONSUMERS if c.consumer_id != "risk-platform"]
    env = Env(consumers=InMemoryConsumerRegistry(others))
    await env.seed()
    with pytest.raises(RuntimeError, match="risk-platform is not registered"):
        await env.service.optimize(UseCase.LOGIN, requested_by="analyst-01")


def test_template_leaves_bands_without_an_allow_band_alone() -> None:

    bands = [{"max_score": 100, "outcome": "deny"}]
    context = {"bands": bands, "security_floor": {"min_assurance": "low"}}
    request = LlmRequest(
        purpose=AGENT,
        system=mask("s"),
        messages=(LlmMessage(role="user", content=mask(json.dumps(context))),),
        max_tokens=10,
    )
    assert json.loads(template_suggestion(request))["bands"] == bands
    assert json.loads(fake_answer(request))["bands"] == bands
