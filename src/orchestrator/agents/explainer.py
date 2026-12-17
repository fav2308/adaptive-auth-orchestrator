"""Decision explainer agent and its service (Phase 3 step 8, ADR-0020).

Explains a **recorded** decision to internal analysts and support, on demand. It never
re-evaluates or changes the decision. The explanation is a proposal of kind
``explanation`` about ``decision:<audit id>``: the first request generates it (billed to
the consumer that owns the decision), later requests for the same decision and explainer
version read it back (no LLM call, no cost).

Graph: ``explain`` (one LLM call, structured JSON) -> ``verify`` (every reason code of the
decision explained, none invented) -> ``propose``.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import JsonValue

from orchestrator.agents.runtime import AgentOutputError, AgentRunner, AgentSession, masked_json
from orchestrator.domain.agents import AgentBudget, RunStatus
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.explanation import (
    REASON_GLOSSARY,
    DecisionFacts,
    Explanation,
    unfaithful,
)
from orchestrator.domain.llm import DEFAULT_MODEL, LlmMessage, LlmRequest
from orchestrator.domain.pii import MaskedText, mask
from orchestrator.ports.agent_store import AgentStore
from orchestrator.ports.audit_log import AuditLog

AGENT = "decision-explainer"
VERSION = "1"
KIND = "explanation"
AUDIENCE = "internal"
_FACTS_MARK = "FATOS DA DECISÃO (JSON):"

SYSTEM = """\
Você explica decisões de autenticação adaptativa para analistas internos de risco e suporte.
A decisão já foi tomada por regras determinísticas; você só a explica, nunca a reavalia.

Regras:
- Use apenas os fatos fornecidos. Não invente sinais, valores, regras ou motivos.
- Explique cada código de `reason_codes` exatamente uma vez, partindo do `glossary`, e não cite
  nenhum outro código.
- Escreva em português do Brasil, em tom neutro e objetivo, para um público interno.
- `summary`: até 3 frases com o resultado e o principal motivo.
- `next_step`: o que acontece agora para o cliente (fator pedido, negação ou revisão manual).

Responda somente com um objeto JSON neste formato:
{"summary": "...", "factors": [{"reason_code": "CODIGO", "text": "..."}], "next_step": "..."}
"""


class ExplainerState(TypedDict, total=False):
    facts: dict[str, Any]
    explanation: dict[str, Any]


@dataclass(frozen=True)
class DecisionExplainer:
    name: str = AGENT
    version: str = VERSION
    budget: AgentBudget = field(
        default_factory=lambda: AgentBudget(
            max_llm_calls=1, max_tokens=30_000, max_tool_calls=0, max_graph_steps=10
        )
    )
    model: str = DEFAULT_MODEL
    max_tokens: int = 1500

    def build(self, session: AgentSession) -> CompiledStateGraph[Any, Any, Any, Any]:
        async def explain(state: ExplainerState) -> ExplainerState:
            facts = DecisionFacts.model_validate(state["facts"])
            request = LlmRequest(
                purpose=AGENT,
                system=mask(SYSTEM),
                messages=(LlmMessage(role="user", content=facts_message(facts)),),
                model=self.model,
                max_tokens=self.max_tokens,
                effort="low",
            )
            explanation = await session.ask_json(request, Explanation)
            return {"explanation": explanation.model_dump(mode="json")}

        def verify(state: ExplainerState) -> ExplainerState:
            facts = DecisionFacts.model_validate(state["facts"])
            problems = unfaithful(Explanation.model_validate(state["explanation"]), facts)
            if problems:
                msg = "explanation is not faithful to the decision: " + "; ".join(problems)
                raise AgentOutputError(msg)
            return {}

        def propose(state: ExplainerState) -> ExplainerState:
            facts = DecisionFacts.model_validate(state["facts"])
            explanation = Explanation.model_validate(state["explanation"])
            session.propose(
                KIND,
                explanation.summary,
                {
                    "agent_version": self.version,
                    "event_id": str(facts.event_id),
                    "decision_audit_id": str(facts.decision_audit_id),
                    "audience": AUDIENCE,
                    "explanation": explanation.model_dump(mode="json"),
                },
                subject_ref=subject_ref(facts.decision_audit_id),
            )
            return {}

        graph = StateGraph(ExplainerState)
        graph.add_node("explain", explain)
        graph.add_node("verify", verify)
        graph.add_node("propose", propose)
        graph.add_edge(START, "explain")
        graph.add_edge("explain", "verify")
        graph.add_edge("verify", "propose")
        graph.add_edge("propose", END)
        return graph.compile()


def subject_ref(decision_audit_id: UUID) -> str:
    return f"decision:{decision_audit_id}"


async def cached_explanation(store: AgentStore, decision_audit_id: UUID) -> Explanation | None:
    """The explanation already generated for a decision, if any; never calls the model."""
    agent = DecisionExplainer()
    cached = await store.latest_proposal(agent.name, KIND, subject_ref(decision_audit_id))
    if cached is None or cached.payload.get("agent_version") != agent.version:
        return None
    return Explanation.model_validate(cached.payload["explanation"])


def facts_message(facts: DecisionFacts) -> MaskedText:
    """The user message: the facts as JSON after a fixed marker, masked."""
    body = masked_json(facts.model_dump(mode="json", exclude={"decision_audit_id"}))
    return mask(f"{_FACTS_MARK}\n{body.text}")


def template_answer(request: LlmRequest) -> str:
    """A deterministic explanation from the glossary, for the ``fake`` LLM backend.

    Lets the endpoint run end to end in demos, tests and CI without a model.
    """
    text = request.messages[-1].content.text
    facts = json.loads(text.split(_FACTS_MARK, 1)[1])
    factors = [
        {"reason_code": code, "text": REASON_GLOSSARY.get(code, "Sem descrição.")}
        for code in dict.fromkeys(facts["reason_codes"])
    ]
    next_step = {
        "allow": "A operação segue sem fricção adicional.",
        "step_up": f"O cliente precisa confirmar com o fator {facts['selected_factor']}.",
        "deny": "A operação foi negada.",
        "manual_review": "A operação aguarda revisão manual.",
    }.get(facts["outcome"], "Sem próximo passo definido.")
    summary = (
        f"Decisão {facts['outcome']} com score {facts['score']} "
        f"(política {facts['policy_version']})."
    )
    return json.dumps({"summary": summary, "factors": factors, "next_step": next_step})


class ExplainerDisabledError(RuntimeError):
    code = "EXPLAINER_DISABLED"

    def __init__(self) -> None:
        super().__init__("explanations are off: set AAO_LLM_BACKEND to fake or anthropic")


class DecisionNotFoundError(LookupError):
    code = "DECISION_NOT_FOUND"


class ExplanationUnavailableError(RuntimeError):
    code = "EXPLANATION_UNAVAILABLE"

    def __init__(self, status: RunStatus, run_id: UUID) -> None:
        super().__init__(f"the explanation could not be generated (run {run_id}: {status})")
        self.status = status
        self.run_id = run_id


@dataclass(frozen=True, slots=True)
class ExplanationView:
    event_id: UUID
    decision_audit_id: UUID
    explanation: Explanation
    cached: bool
    run_id: UUID
    generated_at: datetime
    agent_version: str
    audience: str = AUDIENCE


@dataclass
class ExplanationService:
    """Find the caller's latest decision for an event and explain it (cached)."""

    audit: AuditLog
    runner: AgentRunner
    store: AgentStore
    agent: DecisionExplainer = field(default_factory=DecisionExplainer)

    async def explain(self, consumer_id: str, event_id: UUID) -> ExplanationView:
        """Raises ``DecisionNotFoundError`` when the consumer has no decision for the event
        (also when the event belongs to another consumer) and ``ExplanationUnavailableError``
        when the run does not complete."""
        entry = await self._latest_decision(consumer_id, event_id)
        facts = DecisionFacts.from_audit(entry.audit_id, entry.timestamp, entry.payload)
        ref = subject_ref(entry.audit_id)
        cached = await self.store.latest_proposal(self.agent.name, KIND, ref)
        if cached is not None and cached.payload.get("agent_version") == self.agent.version:
            return _view(facts, cached.payload, cached.run_id, cached.created_at, cached=True)
        # Billed to the consumer that owns the decision, which is the caller.
        context = AuthEvent.model_validate(entry.payload.get("event")).context
        outcome = await self.runner.run(
            self.agent,
            context,
            {"facts": facts.model_dump(mode="json")},
            requested_by=consumer_id,
            subject_ref=ref,
        )
        if outcome.run.status is not RunStatus.COMPLETED or not outcome.proposals:
            raise ExplanationUnavailableError(outcome.run.status, outcome.run.run_id)
        proposal = outcome.proposals[-1]
        return _view(facts, proposal.payload, proposal.run_id, proposal.created_at, cached=False)

    async def _latest_decision(self, consumer_id: str, event_id: UUID) -> AuditEntry:
        entries = [
            e
            for e in await self.audit.for_event(event_id)
            if e.type == "decision" and _consumer_of(e.payload) == consumer_id
        ]
        if not entries:
            msg = f"no decision for event {event_id}"
            raise DecisionNotFoundError(msg)
        return max(entries, key=lambda e: e.sequence)


def _consumer_of(payload: dict[str, JsonValue]) -> object:
    event = payload.get("event")
    context = event.get("context") if isinstance(event, dict) else None
    return context.get("consumer_id") if isinstance(context, dict) else None


def _view(
    facts: DecisionFacts,
    payload: dict[str, JsonValue],
    run_id: UUID,
    generated_at: datetime,
    *,
    cached: bool,
) -> ExplanationView:
    return ExplanationView(
        event_id=facts.event_id,
        decision_audit_id=facts.decision_audit_id,
        explanation=Explanation.model_validate(payload["explanation"]),
        cached=cached,
        run_id=run_id,
        generated_at=generated_at,
        agent_version=str(payload["agent_version"]),
    )
