"""Policy optimizer agent and service (Phase 3 step 10, ADR-0022).

The agent proposes new score bands for **one** use case of a registered policy, measures them
with the backtest (step 5) and, when they do not lower fraud interception, the service
registers the candidate as a **draft** in the existing policy lifecycle. It never shadows or
activates anything: that stays with a human (``policies shadow|activate --approved-by``).

Graph: ``baseline`` (backtest tool) -> ``suggest`` (one LLM call, high effort, JSON) ->
``check`` (deterministic: bounded diff, never weaker than the security floor; one retry with
the violations) -> ``evaluate`` (backtest tool on the candidate) -> ``propose`` (kind
``policy_draft`` with the diff, both metric sets and the gate result).

The model sees bands, floors and aggregate metrics only: no event, subject or device.
Runs are billed to the internal ``risk-platform`` consumer (Phase 3 decision 3).
"""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import JsonValue

from orchestrator.agents.runtime import AgentOutputError, AgentRunner, AgentSession, masked_json
from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.agents import AgentBudget, RunStatus, RunTrigger
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import UseCase
from orchestrator.domain.llm import DEFAULT_MODEL, LlmMessage, LlmRequest
from orchestrator.domain.pii import mask
from orchestrator.domain.policy import SECURITY_FLOORS, Policy
from orchestrator.domain.policy_diff import (
    MAX_CHANGED_SCORES,
    MAX_RANK_SHIFT,
    PolicyDiff,
    PolicyDiffError,
    PolicySuggestion,
    apply_diff,
    bands_view,
    build_diff,
    check_diff,
    floor_view,
)
from orchestrator.domain.policy_lifecycle import PolicyStatus
from orchestrator.domain.review import INTERNAL_CONSUMER
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.policy_registry import PolicyDrafts

AGENT = "policy-optimizer"
VERSION = "1"
KIND = "policy_draft"
#: Suggestions per run: the first, plus one retry told what the check rejected.
MAX_ATTEMPTS = 2

SYSTEM = f"""\
Você ajuda o time de risco a calibrar a política de autenticação adaptativa. Para um caso de
uso, a política mapeia faixas de score de risco (0 a 100) em desfechos: `allow`,
`step_up:low`, `step_up:substantial`, `step_up:high`, `manual_review` ou `deny`.

Você recebe as faixas atuais, o piso de segurança do caso de uso e as métricas de um backtest
sobre o histórico rotulado (sintético). Proponha novas faixas que melhorem o equilíbrio entre
interceptar fraude e não atritar clientes legítimos.

Regras (verificadas por código; uma proposta que as viole é rejeitada):
- No máximo {MAX_CHANGED_SCORES} scores podem mudar de desfecho.
- Nenhum score pode mudar mais de {MAX_RANK_SHIFT} posições na escala allow < step_up:low <
  step_up:substantial < step_up:high < manual_review < deny.
- Nenhum score alterado pode ficar abaixo do piso de segurança (assurance mínima; `deny` a
  partir de `deny_from_score`, quando houver).
- As faixas são crescentes, a última termina em 100; no máximo 8 faixas.
- Não reduza a interceptação de fraude: uma proposta que a reduza não vira rascunho.

Escreva `rationale` e `expected_effect` em português do Brasil, para um público interno.
Responda somente com um objeto JSON neste formato:
{{"bands": [{{"max_score": 29, "outcome": "allow"}}, ...], "rationale": "...",
 "expected_effect": "..."}}
"""


class OptimizerState(TypedDict, total=False):
    use_case: str
    base_policy: dict[str, Any]
    baseline: dict[str, Any]
    suggestion: dict[str, Any]
    attempts: int
    violations: list[str]
    diff: dict[str, Any]
    candidate_policy: dict[str, Any]
    candidate: dict[str, Any]


def _context(state: OptimizerState) -> dict[str, JsonValue]:
    policy = Policy.model_validate(state["base_policy"])
    use_case = UseCase(state["use_case"])
    baseline = state["baseline"]
    return {
        "policy_version": policy.version,
        "use_case": use_case.value,
        "bands": json.loads(json.dumps(bands_view(policy.use_cases[use_case]))),
        "security_floor": json.loads(json.dumps(floor_view(SECURITY_FLOORS[use_case]))),
        "backtest": {
            "window": {"start": baseline["start"], "end": baseline["end"]},
            "scorer_version": baseline["scorer_version"],
            "use_case": baseline["use_case"],
            "overall": baseline["overall"],
        },
    }


@dataclass(frozen=True)
class PolicyOptimizer:
    name: str = AGENT
    version: str = VERSION
    budget: AgentBudget = field(
        default_factory=lambda: AgentBudget(
            max_llm_calls=MAX_ATTEMPTS,
            max_tokens=80_000,
            max_cost_brl=Decimal("3.0000"),
            max_tool_calls=2,
            max_graph_steps=16,
        )
    )
    model: str = DEFAULT_MODEL
    max_tokens: int = 6000

    def build(self, session: AgentSession) -> CompiledStateGraph[Any, Any, Any, Any]:
        async def baseline(state: OptimizerState) -> OptimizerState:
            result = await session.tool(
                "backtest", policy=state["base_policy"], use_case=state["use_case"]
            )
            return {"baseline": _object(result), "attempts": 0, "violations": []}

        async def suggest(state: OptimizerState) -> OptimizerState:
            messages = [LlmMessage(role="user", content=masked_json(_context(state)))]
            if state.get("violations"):
                messages += [
                    LlmMessage(role="assistant", content=masked_json(state["suggestion"])),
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
                effort="high",
            )
            suggestion = await session.ask_json(request, PolicySuggestion)
            return {
                "suggestion": suggestion.model_dump(mode="json"),
                "attempts": state.get("attempts", 0) + 1,
            }

        def check(state: OptimizerState) -> OptimizerState:
            base = Policy.model_validate(state["base_policy"])
            suggestion = PolicySuggestion.model_validate(state["suggestion"])
            try:
                diff = build_diff(base, UseCase(state["use_case"]), suggestion)
                violations = check_diff(diff)
            except PolicyDiffError as exc:
                violations = exc.violations
            if violations:
                if state["attempts"] >= MAX_ATTEMPTS:
                    msg = f"suggestion rejected: {'; '.join(violations)}"
                    raise AgentOutputError(msg)
                return {"violations": violations}
            candidate = apply_diff(base, diff)
            return {
                "violations": [],
                "diff": diff.model_dump(mode="json"),
                "candidate_policy": candidate.model_dump(mode="json"),
            }

        def after_check(state: OptimizerState) -> str:
            return "suggest" if state.get("violations") else "evaluate"

        async def evaluate(state: OptimizerState) -> OptimizerState:
            result = await session.tool(
                "backtest", policy=state["candidate_policy"], use_case=state["use_case"]
            )
            return {"candidate": _object(result)}

        def propose(state: OptimizerState) -> OptimizerState:
            diff = PolicyDiff.model_validate(state["diff"])
            suggestion = PolicySuggestion.model_validate(state["suggestion"])
            regressions = gate(state["baseline"], state["candidate"])
            session.propose(
                KIND,
                suggestion.rationale,
                {
                    "agent_version": self.version,
                    "base_version": diff.base_version,
                    "candidate_version": state["candidate_policy"]["version"],
                    "use_case": diff.use_case.value,
                    "diff": json.loads(json.dumps(diff.summary())),
                    "expected_effect": suggestion.expected_effect,
                    "attempts": state["attempts"],
                    "baseline": state["baseline"],
                    "candidate": state["candidate"],
                    "gate": {
                        "passed": not regressions,
                        "regressions": list[JsonValue](regressions),
                    },
                    "candidate_policy": state["candidate_policy"],
                },
                subject_ref=subject_ref(diff.base_version, diff.use_case),
            )
            return {}

        graph = StateGraph(OptimizerState)
        graph.add_node("baseline", baseline)
        graph.add_node("suggest", suggest)
        graph.add_node("check", check)
        graph.add_node("evaluate", evaluate)
        graph.add_node("propose", propose)
        graph.add_edge(START, "baseline")
        graph.add_edge("baseline", "suggest")
        graph.add_edge("suggest", "check")
        graph.add_conditional_edges(
            "check", after_check, {"suggest": "suggest", "evaluate": "evaluate"}
        )
        graph.add_edge("evaluate", "propose")
        graph.add_edge("propose", END)
        return graph.compile()


def _object(value: JsonValue) -> dict[str, Any]:
    if not isinstance(value, dict):
        msg = "backtest tool returned no object"
        raise AgentOutputError(msg)
    return value


def subject_ref(base_version: str, use_case: UseCase) -> str:
    return f"policy:{base_version}:{use_case.value}"


#: Metrics where the candidate may not be lower than the baseline.
_MUST_NOT_DROP = (
    "fraud_stop_rate",
    "attack_stop_rate",
    "fraud_intercept_rate",
    "attack_intercept_rate",
)
#: Money metrics that may not grow.
_MUST_NOT_GROW = ("fraud_value_allowed_brl", "fraud_value_unstopped_brl")


def gate(baseline: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    """Security regressions of ``candidate`` versus ``baseline`` (empty: may be a draft).

    Stops and interception may not drop, and the fraud value let through (allowed, or stepped
    up with a factor the attacker defeats) may not grow, overall or in the use case. Friction
    and cost may move either way: weighing them is the human's call.
    """
    regressions = []
    for segment in ("overall", "use_case"):
        before, after = baseline.get(segment), candidate.get(segment)
        if not before or not after:
            continue
        for key in _MUST_NOT_DROP:
            if before[key] is not None and (after[key] is None or after[key] < before[key]):
                regressions.append(f"{segment}.{key}: {before[key]} -> {after[key]}")
        for key in _MUST_NOT_GROW:
            value_before, value_after = Decimal(before[key]), Decimal(after[key])
            if value_after > value_before:
                regressions.append(f"{segment}.{key}: {value_before} -> {value_after}")
    return regressions


class PolicyNotFoundError(LookupError):
    code = "POLICY_NOT_FOUND"


class OptimizationUnavailableError(RuntimeError):
    def __init__(self, status: RunStatus, run_id: UUID, error: str | None) -> None:
        super().__init__(f"no proposal (run {run_id}: {status}{f', {error}' if error else ''})")
        self.status = status
        self.run_id = run_id


@dataclass(frozen=True, slots=True)
class Optimization:
    run_id: UUID
    proposal_id: UUID
    base_version: str
    candidate: Policy
    use_case: UseCase
    diff: dict[str, Any]
    baseline: dict[str, Any]
    metrics: dict[str, Any]
    regressions: tuple[str, ...]
    rationale: str
    expected_effect: str
    #: ``True`` if registered now, ``False`` if it already was, ``None`` if not submitted.
    registered: bool | None

    @property
    def submitted(self) -> bool:
        return self.registered is not None


@dataclass
class PolicyOptimizerService:
    drafts: PolicyDrafts
    consumers: ConsumerRegistry
    runner: AgentRunner
    agent: PolicyOptimizer = field(default_factory=PolicyOptimizer)
    clock: Clock = utc_now

    async def optimize(
        self,
        use_case: UseCase,
        *,
        requested_by: str,
        base_version: str | None = None,
        trigger: RunTrigger = RunTrigger.ON_DEMAND,
    ) -> Optimization:
        """Run the optimizer on ``base_version`` (default: the active policy). A candidate
        that passes the gate is registered as a draft by ``policy-optimizer``; nothing is
        shadowed or activated. Raises ``PolicyNotFoundError`` and
        ``OptimizationUnavailableError``."""
        base = await self._base(base_version)
        outcome = await self.runner.run(
            self.agent,
            await self._internal_context(use_case),
            {"use_case": use_case.value, "base_policy": base.model_dump(mode="json")},
            requested_by=requested_by,
            trigger=trigger,
            subject_ref=subject_ref(base.version, use_case),
        )
        if outcome.run.status is not RunStatus.COMPLETED or not outcome.proposals:
            raise OptimizationUnavailableError(
                outcome.run.status, outcome.run.run_id, outcome.run.error
            )
        proposal = outcome.proposals[-1]
        payload: dict[str, Any] = proposal.payload
        candidate = Policy.model_validate(payload["candidate_policy"])
        regressions = tuple(payload["gate"]["regressions"])
        registered = None
        if not regressions:
            registered = await self.drafts.register(candidate, self.agent.name, self.clock())
        return Optimization(
            run_id=proposal.run_id,
            proposal_id=proposal.proposal_id,
            base_version=base.version,
            candidate=candidate,
            use_case=use_case,
            diff=payload["diff"],
            baseline=payload["baseline"],
            metrics=payload["candidate"],
            regressions=regressions,
            rationale=proposal.summary,
            expected_effect=payload["expected_effect"],
            registered=registered,
        )

    async def _base(self, version: str | None) -> Policy:
        overview = await self.drafts.overview()
        for policy, status in overview:
            if policy.version == version or (version is None and status is PolicyStatus.ACTIVE):
                return policy
        msg = (
            f"policy {version!r} is not registered"
            if version
            else "no active policy (run `policies seed`)"
        )
        raise PolicyNotFoundError(msg)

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


_FIRST_STEP = {0: "step_up:low", 1: "step_up:low", 2: "step_up:substantial", 3: "step_up:high"}


def template_suggestion(request: LlmRequest) -> str:
    """A deterministic suggestion for the ``fake`` backend: the top 5 scores of the first
    ``allow`` band ask for the floor's factor (at least ``low``). Bands are unchanged when
    there is no such band, which the check rejects."""
    data = json.loads(request.messages[0].content.text)
    floor = data["security_floor"]["min_assurance"]
    level = {"none": 0, "low": 1, "substantial": 2, "high": 3}[floor]
    bands: list[dict[str, Any]] = []
    split = False
    for band in data["bands"]:
        if not split and band["outcome"] == "allow" and band["max_score"] >= 5:
            low = band["max_score"] - 5
            bands.append({"max_score": low, "outcome": "allow"})
            bands.append({"max_score": band["max_score"], "outcome": _FIRST_STEP[level]})
            split = True
        else:
            bands.append(band)
    return json.dumps(
        {
            "bands": bands,
            "rationale": "Sugestão automática: os 5 scores mais altos da faixa liberada pedem "
            "o fator mínimo.",
            "expected_effect": "Mais interceptação no topo da faixa liberada, com algum atrito.",
        }
    )
