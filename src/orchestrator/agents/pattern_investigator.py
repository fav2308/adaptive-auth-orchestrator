"""Pattern investigator agent and service (Phase 3 step 11, ADR-0035).

Graph: ``scan`` (the ``pattern_scan`` tool: fixed detectors over the lake, no labels) ->
``hypothesize`` (one LLM call, JSON) -> ``check`` (deterministic: every hypothesis cites
existing findings and every finding is read; one retry with the violations) -> ``propose``
(kind ``pattern_report``: the findings and the hypotheses). With no finding, the run ends
without calling the model.

A report changes nothing: it is for an analyst, who may open a rule change through the
existing paths (ADR, policy lifecycle). The model sees the findings' aggregates and examples
without their ids (the report keeps them), masked; never a label. Runs are billed to the
internal ``risk-platform``.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import JsonValue

from orchestrator.agents.runtime import AgentOutputError, AgentRunner, AgentSession, masked_json
from orchestrator.domain.agents import AgentBudget, RunStatus, RunTrigger
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import UseCase
from orchestrator.domain.llm import DEFAULT_MODEL, LlmMessage, LlmRequest
from orchestrator.domain.patterns import (
    MAX_HYPOTHESES,
    Finding,
    Hypothesis,
    PatternAnswer,
    check_answer,
)
from orchestrator.domain.pii import mask
from orchestrator.domain.review import INTERNAL_CONSUMER
from orchestrator.ports.consumer_registry import ConsumerRegistry

AGENT = "pattern-investigator"
VERSION = "1"
KIND = "pattern_report"
MAX_ATTEMPTS = 2

SYSTEM = f"""\
Você ajuda o time de prevenção a fraude a investigar padrões no histórico de autenticação de
um caso de uso (login, Pix, pedido de crédito ou alteração cadastral). Detectores
determinísticos já varreram o histórico e devolveram **achados** (F1, F2...): grupos de
dispositivos, redes ou clientes que se comportam como padrões de abuso conhecidos, ou dias com
pico de um sinal de risco. Cada achado traz métricas agregadas e os números de alguns
exemplos, sem identificação. Você não vê rótulos de fraude.

Escreva até {MAX_HYPOTHESES} hipóteses que expliquem os achados. Regras (verificadas por
código; uma resposta que as viole é rejeitada):
- Cada hipótese cita em `finding_ids` os achados que a sustentam (pelo menos um, só ids que
  existem).
- Todo achado é lido por alguma hipótese: agrupe achados que contam a mesma história; se um
  achado parecer comportamento legítimo, diga isso numa hipótese.
- `confidence` é `low`, `medium` ou `high`, conforme a força da evidência.
- `suggested_action` é uma investigação ou uma regra a avaliar com backtest; nunca uma
  mudança direta em política ou decisão.
- Não invente números: use os das métricas.

Escreva em português do Brasil, para um público interno. Responda somente com um objeto JSON:
{{"summary": "...", "hypotheses": [{{"title": "...", "finding_ids": ["F1"],
 "explanation": "...", "suggested_action": "...", "confidence": "medium"}}]}}
"""


class InvestigatorState(TypedDict, total=False):
    use_case: str
    scan: dict[str, Any]
    answer: dict[str, Any]
    attempts: int
    violations: list[str]


@dataclass(frozen=True)
class PatternInvestigator:
    name: str = AGENT
    version: str = VERSION
    budget: AgentBudget = field(
        default_factory=lambda: AgentBudget(
            max_llm_calls=MAX_ATTEMPTS,
            max_tokens=60_000,
            max_cost_brl=Decimal("3.0000"),
            max_tool_calls=1,
            max_graph_steps=12,
        )
    )
    model: str = DEFAULT_MODEL
    max_tokens: int = 6000

    def build(self, session: AgentSession) -> CompiledStateGraph[Any, Any, Any, Any]:
        async def scan(state: InvestigatorState) -> InvestigatorState:
            result = await session.tool("pattern_scan", use_case=state["use_case"])
            if not isinstance(result, dict):
                msg = "pattern_scan returned no object"
                raise AgentOutputError(msg)
            return {"scan": result, "attempts": 0, "violations": []}

        def after_scan(state: InvestigatorState) -> str:
            return "hypothesize" if state["scan"]["findings"] else "propose"

        async def hypothesize(state: InvestigatorState) -> InvestigatorState:
            messages = [LlmMessage(role="user", content=masked_json(for_model(state["scan"])))]
            if state.get("violations"):
                messages += [
                    LlmMessage(role="assistant", content=masked_json(state["answer"])),
                    LlmMessage(
                        role="user",
                        content=masked_json(
                            {"rejected": list[JsonValue](state["violations"]), "retry": True}
                        ),
                    ),
                ]
            request = LlmRequest(
                purpose=AGENT,
                system=mask(SYSTEM),
                messages=tuple(messages),
                model=self.model,
                max_tokens=self.max_tokens,
                effort="medium",
            )
            answer = await session.ask_json(request, PatternAnswer)
            return {
                "answer": answer.model_dump(mode="json"),
                "attempts": state.get("attempts", 0) + 1,
            }

        def check(state: InvestigatorState) -> InvestigatorState:
            answer = PatternAnswer.model_validate(state["answer"])
            violations = check_answer(answer, _findings(state))
            if violations and state["attempts"] >= MAX_ATTEMPTS:
                msg = f"answer rejected: {'; '.join(violations)}"
                raise AgentOutputError(msg)
            return {"violations": violations}

        def after_check(state: InvestigatorState) -> str:
            return "hypothesize" if state.get("violations") else "propose"

        def propose(state: InvestigatorState) -> InvestigatorState:
            scan_result = state["scan"]
            answer = PatternAnswer.model_validate(state["answer"]) if state.get("answer") else None
            summary = answer.summary if answer else "Nenhum padrão encontrado pelos detectores."
            session.propose(
                KIND,
                summary,
                {
                    "agent_version": self.version,
                    "use_case": state["use_case"],
                    "start": scan_result["start"],
                    "end": scan_result["end"],
                    "thresholds": scan_result["thresholds"],
                    "findings": scan_result["findings"],
                    "hypotheses": [h.model_dump(mode="json") for h in answer.hypotheses]
                    if answer
                    else [],
                    "attempts": state.get("attempts", 0),
                },
                subject_ref=subject_ref(
                    UseCase(state["use_case"]), scan_result["start"], scan_result["end"]
                ),
            )
            return {}

        graph = StateGraph(InvestigatorState)
        graph.add_node("scan", scan)
        graph.add_node("hypothesize", hypothesize)
        graph.add_node("check", check)
        graph.add_node("propose", propose)
        graph.add_edge(START, "scan")
        graph.add_conditional_edges(
            "scan", after_scan, {"hypothesize": "hypothesize", "propose": "propose"}
        )
        graph.add_edge("hypothesize", "check")
        graph.add_conditional_edges(
            "check", after_check, {"hypothesize": "hypothesize", "propose": "propose"}
        )
        graph.add_edge("propose", END)
        return graph.compile()


def for_model(scan: dict[str, Any]) -> dict[str, JsonValue]:
    """The scan without the examples' ids: the model reads numbers, not who (data
    minimization); the analyst's report keeps the ids."""
    findings: list[JsonValue] = [
        {
            **finding,
            "examples": [
                {k: v for k, v in example.items() if k != "ref"} for example in finding["examples"]
            ],
        }
        for finding in scan["findings"]
    ]
    return {**scan, "findings": findings}


def _findings(state: InvestigatorState) -> list[Finding]:
    return [Finding.model_validate(f) for f in state["scan"]["findings"]]


def subject_ref(use_case: UseCase, start: str, end: str) -> str:
    return f"patterns:{use_case.value}:{start[:10]}:{end[:10]}"


class InvestigationUnavailableError(RuntimeError):
    def __init__(self, status: RunStatus, run_id: UUID, error: str | None) -> None:
        super().__init__(f"no report (run {run_id}: {status}{f', {error}' if error else ''})")
        self.status = status
        self.run_id = run_id


@dataclass(frozen=True, slots=True)
class Investigation:
    run_id: UUID
    proposal_id: UUID
    use_case: UseCase
    start: datetime
    end: datetime
    summary: str
    findings: tuple[Finding, ...]
    hypotheses: tuple[Hypothesis, ...]
    llm_calls: int
    cost_brl: Decimal


@dataclass
class PatternInvestigatorService:
    consumers: ConsumerRegistry
    runner: AgentRunner
    agent: PatternInvestigator = field(default_factory=PatternInvestigator)

    async def investigate(
        self,
        use_case: UseCase,
        *,
        requested_by: str,
        trigger: RunTrigger = RunTrigger.ON_DEMAND,
    ) -> Investigation:
        """Scan ``use_case`` and ask for hypotheses; raises ``InvestigationUnavailableError``
        when the run does not complete. Nothing is changed: the report is a proposal."""
        outcome = await self.runner.run(
            self.agent,
            await self._internal_context(use_case),
            {"use_case": use_case.value},
            requested_by=requested_by,
            trigger=trigger,
        )
        if outcome.run.status is not RunStatus.COMPLETED or not outcome.proposals:
            raise InvestigationUnavailableError(
                outcome.run.status, outcome.run.run_id, outcome.run.error
            )
        proposal = outcome.proposals[-1]
        payload: dict[str, Any] = proposal.payload
        return Investigation(
            run_id=proposal.run_id,
            proposal_id=proposal.proposal_id,
            use_case=use_case,
            start=datetime.fromisoformat(payload["start"]),
            end=datetime.fromisoformat(payload["end"]),
            summary=proposal.summary,
            findings=tuple(Finding.model_validate(f) for f in payload["findings"]),
            hypotheses=tuple(Hypothesis.model_validate(h) for h in payload["hypotheses"]),
            llm_calls=outcome.run.usage.llm_calls,
            cost_brl=outcome.run.usage.cost_brl,
        )

    async def _internal_context(self, use_case: UseCase) -> ConsumptionContext:
        consumer = await self.consumers.get(INTERNAL_CONSUMER)
        if consumer is None:
            msg = f"internal consumer {INTERNAL_CONSUMER} is not registered"
            raise RuntimeError(msg)
        context = ConsumptionContext(
            consumer_id=consumer.consumer_id,
            cost_center=consumer.cost_center,
            business_unit=consumer.business_unit,
            use_case=use_case,
        )
        validate_context(context, consumer)
        return context


def template_hypotheses(request: LlmRequest) -> str:
    """A deterministic answer for the ``fake`` backend: one hypothesis per detector, citing
    its findings, with ``low`` confidence (a template reads nothing)."""
    data = json.loads(request.messages[0].content.text)
    by_detector: dict[str, list[str]] = {}
    for finding in data["findings"]:
        by_detector.setdefault(finding["detector"], []).append(finding["finding_id"])
    hypotheses = [
        {
            "title": f"Padrão do detector {detector}",
            "finding_ids": ids,
            "explanation": "Hipótese automática: os achados deste detector podem indicar "
            "abuso coordenado.",
            "suggested_action": "Investigar os exemplos e avaliar uma regra com backtest.",
            "confidence": "low",
        }
        for detector, ids in list(by_detector.items())[:MAX_HYPOTHESES]
    ]
    return json.dumps(
        {
            "summary": f"Resumo automático: {len(data['findings'])} achado(s) em "
            f"{len(by_detector)} detector(es).",
            "hypotheses": hypotheses,
        }
    )
