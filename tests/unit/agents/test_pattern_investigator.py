"""Pattern investigator: hypotheses grounded in deterministic findings, a report only."""

import json
from collections.abc import Callable
from datetime import datetime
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
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.agents.pattern_investigator import (
    AGENT,
    KIND,
    InvestigationUnavailableError,
    PatternInvestigatorService,
    subject_ref,
    template_hypotheses,
)
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import AgentTool, ScanWindow, pattern_tools
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import fake_answer
from orchestrator.cli_patterns import format_investigation
from orchestrator.domain.agents import RunStatus, RunTrigger
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.llm import LlmRequest
from orchestrator.domain.patterns import Finding, PatternThresholds
from tests.factories import FIXED_NOW
from tests.unit.domain.test_patterns import finding

Script = Callable[[LlmRequest], str]
WINDOW = ScanWindow(start=datetime(2026, 12, 1, tzinfo=FIXED_NOW.tzinfo), end=FIXED_NOW)


class _Source:
    def __init__(self, findings: list[Finding]) -> None:
        self.findings = findings
        self.scans: list[tuple[UseCase, datetime, datetime, PatternThresholds]] = []

    def scan(
        self, use_case: UseCase, start: datetime, end: datetime, thresholds: PatternThresholds
    ) -> list[Finding]:
        self.scans.append((use_case, start, end, thresholds))
        return self.findings


FINDINGS = [finding(1), finding(2), finding(3, "signal_spike")]


class Env:
    def __init__(self, script: Script = template_hypotheses, findings: Any = FINDINGS) -> None:
        self.llm = FakeLlm(script)
        self.audit, self.costs = InMemoryAuditLog(), InMemoryCostLedger()
        self.store = InMemoryAgentStore(self.audit)
        self.source = _Source(findings)
        consumers = synthetic_registry()
        gateway = LlmGateway(
            client=self.llm,
            consumers=consumers,
            prices=synthetic_price_catalog(),
            journal=InMemoryDecisionJournal(self.audit, self.costs),
        )
        runner = AgentRunner(
            gateway=gateway,
            store=self.store,
            tools=pattern_tools(self.source, WINDOW),
            clock=lambda: FIXED_NOW,
        )
        self.service = PatternInvestigatorService(consumers=consumers, runner=runner)


async def test_hypotheses_cite_the_findings_and_the_report_changes_nothing() -> None:
    env = Env()
    result = await env.service.investigate(UseCase.PIX, requested_by="analyst-01")
    assert env.source.scans == [(UseCase.PIX, WINDOW.start, WINDOW.end, PatternThresholds())]
    assert result.findings == tuple(FINDINGS)
    assert [h.finding_ids for h in result.hypotheses] == [["F1", "F2"], ["F3"]]
    assert result.summary.startswith("Resumo automático: 3 achado(s)")
    assert (result.start, result.end, result.llm_calls) == (WINDOW.start, WINDOW.end, 1)

    # One medium-effort call that saw the findings without the examples' ids.
    (request,) = env.llm.requests
    assert (request.purpose, request.effort) == (AGENT, "medium")
    sent = json.loads(request.messages[0].content.text)
    assert [f["finding_id"] for f in sent["findings"]] == ["F1", "F2", "F3"]
    assert sent["findings"][0]["examples"] == [{}]
    assert "subj-1" not in request.messages[0].content.text

    # Billed to risk-platform; the report keeps the ids for the analyst.
    run = await env.store.run(result.run_id)
    assert run is not None and run.status is RunStatus.COMPLETED
    assert (run.context.consumer_id, run.context.use_case) == ("risk-platform", UseCase.PIX)
    costs = await env.costs.for_event(result.run_id)
    assert {c.category for c in costs} == {CostCategory.LLM}
    assert result.cost_brl == sum(c.cost_brl for c in costs)
    (proposal,) = await env.store.proposals(result.run_id)
    assert proposal.kind == KIND
    assert proposal.subject_ref == subject_ref(
        UseCase.PIX, WINDOW.start.isoformat(), WINDOW.end.isoformat()
    )
    assert proposal.payload["findings"][0]["examples"] == [{"ref": "subj-1"}]
    text = format_investigation(result)
    assert "H1 (low, F1, F2): Padrão do detector pix_burst" in text
    assert "A proposal: nothing was changed." in text


async def test_no_findings_means_no_model_call() -> None:
    env = Env(findings=[])
    result = await env.service.investigate(
        UseCase.LOGIN, requested_by="scheduler", trigger=RunTrigger.SCHEDULED
    )
    assert env.llm.requests == []
    assert (result.findings, result.hypotheses, result.llm_calls) == ((), (), 0)
    assert result.summary == "Nenhum padrão encontrado pelos detectores."
    run = await env.store.run(result.run_id)
    assert run is not None and run.trigger is RunTrigger.SCHEDULED


def _ignoring_f3(request: LlmRequest) -> str:
    data = json.loads(template_hypotheses(request))
    data["hypotheses"] = data["hypotheses"][:1]
    data["hypotheses"][0]["finding_ids"] = ["F1", "F2", "F9"]
    return json.dumps(data)


async def test_an_ungrounded_answer_is_retried_once_with_the_violations() -> None:
    def script(request: LlmRequest) -> str:
        return _ignoring_f3(request) if len(request.messages) == 1 else template_hypotheses(request)

    env = Env(script)
    result = await env.service.investigate(UseCase.PIX, requested_by="analyst-01")
    assert len(result.hypotheses) == 2
    _first, second = env.llm.requests
    retry = json.loads(second.messages[-1].content.text)
    assert retry == {
        "rejected": [
            "hypothesis 1 cites unknown findings: F9",
            "findings not covered by any hypothesis: F3",
        ],
        "retry": True,
    }
    (proposal,) = await env.store.proposals(result.run_id)
    assert proposal.payload["attempts"] == 2


@pytest.mark.parametrize(
    ("script", "error"),
    [(_ignoring_f3, "answer rejected"), (lambda _r: "sem json", "no JSON")],
)
async def test_unusable_answers_fail_the_run(script: Script, error: str) -> None:
    env = Env(script)
    with pytest.raises(InvestigationUnavailableError, match=error) as caught:
        await env.service.investigate(UseCase.PIX, requested_by="analyst-01")
    assert caught.value.status is RunStatus.FAILED
    assert await env.store.proposals(caught.value.run_id) == ()


async def test_internal_consumer_must_be_registered() -> None:
    env = Env()
    others = [c for c in SYNTHETIC_CONSUMERS if c.consumer_id != "risk-platform"]
    env.service.consumers = InMemoryConsumerRegistry(others)
    with pytest.raises(RuntimeError, match="risk-platform is not registered"):
        await env.service.investigate(UseCase.PIX, requested_by="analyst-01")


def test_the_fake_backend_answers_for_the_investigator() -> None:
    request = LlmRequest.model_validate(
        {
            "purpose": AGENT,
            "system": {"text": "s"},
            "messages": [{"role": "user", "content": {"text": json.dumps({"findings": []})}}],
            "model": "m",
            "max_tokens": 10,
        }
    )
    assert json.loads(fake_answer(request))["hypotheses"] == []


async def test_a_scan_that_returns_no_object_fails_the_run() -> None:
    async def broken(use_case: str) -> JsonValue:
        return [use_case]

    env = Env()
    env.service.runner.tools = {"pattern_scan": AgentTool("pattern_scan", "d", broken)}
    with pytest.raises(InvestigationUnavailableError, match="returned no object"):
        await env.service.investigate(UseCase.PIX, requested_by="analyst-01")
    assert env.llm.requests == []
