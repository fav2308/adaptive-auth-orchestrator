"""Case-review agent and the manual-review service (Phase 3 step 9, ADR-0021).

Human in the loop: the agent only **suggests** an opinion with evidence; a reviewer records the
verdict (CLI), which is what counts. The agent reads the recorded decision and, when a lake is
available, aggregates of the subject's and device's history (read-only tools, ``label_*``
hidden). Ids are used to query the lake but never sent to the model: it sees counts only.

Graph: ``history`` (tools, optional) -> ``assess`` (one LLM call, high effort, JSON) ->
``verify`` (evidence only from sources it had) -> ``propose`` (kind ``review_opinion``).
Opinions are billed to the internal ``risk-platform`` consumer (Phase 3 decision 3).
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

from orchestrator.agents.explainer import subject_ref
from orchestrator.agents.runtime import AgentOutputError, AgentRunner, AgentSession, masked_json
from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.domain.agents import AgentBudget, AgentProposal, RunStatus
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.case_history import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    CaseHistory,
    HistoryItem,
    summarize,
)
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.explanation import DecisionFacts
from orchestrator.domain.llm import DEFAULT_MODEL, LlmMessage, LlmRequest
from orchestrator.domain.pii import mask
from orchestrator.domain.pix_review import is_late, recorded_deadline
from orchestrator.domain.review import INTERNAL_CONSUMER, CaseOpinion, ReviewVerdict, Verdict
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.score_breakdown import ScoreBreakdown, breakdown
from orchestrator.ports.agent_store import AgentStore
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.lake_reader import LakeReadError
from orchestrator.ports.review_store import ReviewStore

AGENT = "case-reviewer"
VERSION = "1"
KIND = "review_opinion"

SYSTEM = """\
Você apoia analistas de risco na revisão manual de eventos de autenticação (login, Pix,
crédito, alteração cadastral). A decisão `manual_review` já foi tomada por regras; um analista
humano dará o veredito. Você só sugere um parecer.

Regras:
- Use apenas os fatos da decisão e o histórico agregado fornecidos. Não invente dados.
- Se o histórico não estiver disponível, não cite histórico como evidência.
- Recomende `fraud`, `legitimate` ou `inconclusive`. Prefira `inconclusive` quando a evidência
  for fraca ou contraditória: um falso positivo custa atrito, um falso negativo custa fraude.
- `evidence`: de 1 a 10 fatos curtos, cada um com `source` = `decision` ou `history`.
- Escreva em português do Brasil, para um público interno.

Responda somente com um objeto JSON neste formato:
{"recommendation": "fraud|legitimate|inconclusive", "confidence": "low|medium|high",
 "rationale": "...", "evidence": [{"source": "decision", "fact": "..."}]}
"""


class ReviewState(TypedDict, total=False):
    facts: dict[str, Any]
    subject_id: str
    device_id: str
    history: dict[str, Any] | None
    opinion: dict[str, Any]


@dataclass(frozen=True)
class CaseReviewer:
    name: str = AGENT
    version: str = VERSION
    budget: AgentBudget = field(
        default_factory=lambda: AgentBudget(
            max_llm_calls=1,
            max_tokens=60_000,
            max_cost_brl=Decimal("2.0000"),
            max_tool_calls=6,
            max_graph_steps=12,
        )
    )
    model: str = DEFAULT_MODEL
    max_tokens: int = 4000

    def build(self, session: AgentSession) -> CompiledStateGraph[Any, Any, Any, Any]:
        async def history(state: ReviewState) -> ReviewState:
            return {"history": await _history(session, state["subject_id"], state["device_id"])}

        async def assess(state: ReviewState) -> ReviewState:
            facts = DecisionFacts.model_validate(state["facts"])
            context: dict[str, JsonValue] = {
                "decision": facts.model_dump(mode="json", exclude={"decision_audit_id"}),
                "history": state.get("history") or "unavailable",
            }
            request = LlmRequest(
                purpose=AGENT,
                system=mask(SYSTEM),
                messages=(LlmMessage(role="user", content=masked_json(context)),),
                model=self.model,
                max_tokens=self.max_tokens,
                effort="high",
            )
            opinion = await session.ask_json(request, CaseOpinion)
            return {"opinion": opinion.model_dump(mode="json")}

        def verify(state: ReviewState) -> ReviewState:
            opinion = CaseOpinion.model_validate(state["opinion"])
            if not state.get("history") and any(e.source == "history" for e in opinion.evidence):
                msg = "opinion cites history, which was not available"
                raise AgentOutputError(msg)
            return {}

        def propose(state: ReviewState) -> ReviewState:
            facts = DecisionFacts.model_validate(state["facts"])
            opinion = CaseOpinion.model_validate(state["opinion"])
            session.propose(
                KIND,
                opinion.rationale,
                {
                    "agent_version": self.version,
                    "event_id": str(facts.event_id),
                    "decision_audit_id": str(facts.decision_audit_id),
                    "history_available": bool(state.get("history")),
                    "opinion": opinion.model_dump(mode="json"),
                },
                subject_ref=subject_ref(facts.decision_audit_id),
            )
            return {}

        graph = StateGraph(ReviewState)
        graph.add_node("history", history)
        graph.add_node("assess", assess)
        graph.add_node("verify", verify)
        graph.add_node("propose", propose)
        graph.add_edge(START, "history")
        graph.add_edge("history", "assess")
        graph.add_edge("assess", "verify")
        graph.add_edge("verify", "propose")
        graph.add_edge("propose", END)
        return graph.compile()


async def _history(session: AgentSession, subject_id: str, device_id: str) -> dict[str, Any] | None:
    """Aggregates from the lake; ``None`` without lake tools or tables. Counts only, no ids."""
    if "lake_count_by" not in session.tools:
        return None
    history: dict[str, Any] = {}
    queries: dict[str, tuple[str, list[str], dict[str, JsonValue]]] = {
        "subject_events_by_use_case": ("auth_events", ["use_case"], {"subject_id": subject_id}),
        "subject_events_by_channel": ("auth_events", ["channel"], {"subject_id": subject_id}),
        "subject_decisions_by_outcome": ("decisions", ["outcome"], {"subject_id": subject_id}),
    }
    for name, (table, group_by, filters) in queries.items():
        try:
            history[name] = await session.tool(
                "lake_count_by", table=table, group_by=group_by, filters=filters
            )
        except LakeReadError:
            history[name] = "unavailable"
    try:
        sharing = await session.tool(
            "lake_count_by",
            table="auth_events",
            group_by=["subject_id"],
            filters={"device_id": device_id},
            limit=100,
        )
        history["device_distinct_subjects"] = len(sharing) if isinstance(sharing, list) else None
    except LakeReadError:
        history["device_distinct_subjects"] = "unavailable"
    available = any(v != "unavailable" for v in history.values())
    return history if available else None


class CaseNotFoundError(LookupError):
    code = "CASE_NOT_FOUND"


class OpinionUnavailableError(RuntimeError):
    def __init__(self, status: RunStatus, run_id: UUID) -> None:
        super().__init__(f"no opinion (run {run_id}: {status})")
        self.status = status
        self.run_id = run_id


@dataclass(frozen=True, slots=True)
class PendingCase:
    event_id: UUID
    decision_audit_id: UUID
    decided_at: datetime
    consumer_id: str
    use_case: str
    score: int
    reason_codes: tuple[str, ...]
    opinion: CaseOpinion | None
    #: A held Pix's deadline (ADR-0034); ``None``: the case has none.
    review_deadline: datetime | None = None


@dataclass(frozen=True, slots=True)
class SuggestedOpinion:
    case: PendingCase
    opinion: CaseOpinion
    proposal_id: UUID
    run_id: UUID
    cached: bool


@dataclass
class CaseReviewService:
    audit: AuditLog
    reviews: ReviewStore
    store: AgentStore
    consumers: ConsumerRegistry
    runner: AgentRunner | None = None
    agent: CaseReviewer = field(default_factory=CaseReviewer)
    clock: Clock = utc_now
    id_factory: IdFactory = new_id

    async def queue(self, limit: int = 50) -> list[PendingCase]:
        """Cases waiting for a verdict: live deadlines first (ADR-0034), then oldest first."""
        pending = await self.reviews.pending(limit, now=self.clock())
        return [await self._case(e) for e in pending]

    async def pending_case(self, event_id: UUID) -> tuple[PendingCase, DecisionFacts]:
        """The pending case of ``event_id`` and the facts of its decision.

        Raises ``CaseNotFoundError`` when there is none, or it was already reviewed."""
        entry = await self._pending(event_id)
        facts = DecisionFacts.from_audit(entry.audit_id, entry.timestamp, entry.payload)
        return await self._case(entry), facts

    async def subject_of(self, event_id: UUID) -> str:
        """The subject of the pending case of ``event_id`` (ADR-0051: its masked CPF)."""
        entry = await self._pending(event_id)
        return AuthEvent.model_validate(entry.payload.get("event")).subject_id

    async def score_breakdown(self, event_id: UUID) -> ScoreBreakdown | None:
        """The points behind the pending case's score, recomputed (ADR-0044)."""
        entry = await self._pending(event_id)
        return breakdown(
            AuthEvent.model_validate(entry.payload.get("event")),
            RiskAssessment.model_validate(entry.payload.get("assessment")),
        )

    async def history(self, event_id: UUID, limit: int = DEFAULT_LIMIT) -> CaseHistory:
        """Earlier decisions of the subject of the pending case of ``event_id`` (ADR-0044).

        Only for a case in the queue (``CaseNotFoundError`` otherwise): the desk reads a
        subject's history only while a person reviews them. Newest first, one item per event
        (its latest decision), the case itself left out."""
        entry = await self._pending(event_id)
        event = AuthEvent.model_validate(entry.payload.get("event"))
        limit = max(1, min(limit, MAX_LIMIT))
        # Re-decisions of an event (step-up) are folded into one item, so read with room to
        # spare; one event beyond the limit, or a full read, means there is more.
        fetch = (limit + 1) * 3
        entries = await self.audit.for_subject(event.subject_id, limit=fetch)
        latest: dict[UUID, AuditEntry] = {}
        for found in entries:
            if found.event_id != event_id and found.event_id not in latest:
                latest[found.event_id] = found
        chosen = list(latest.values())[:limit]
        items: list[HistoryItem] = []
        devices = [event.device_id]
        for found in chosen:
            past = AuthEvent.model_validate(found.payload.get("event"))
            facts = DecisionFacts.from_audit(found.audit_id, found.timestamp, found.payload)
            verdict = (
                await self.reviews.verdict_for(found.audit_id)
                if facts.outcome == "manual_review"
                else None
            )
            devices.append(past.device_id)
            items.append(
                HistoryItem(
                    event_id=past.event_id,
                    decided_at=found.timestamp,
                    consumer_id=past.context.consumer_id,
                    use_case=facts.use_case,
                    channel=facts.channel,
                    value_brl=facts.value_brl,
                    outcome=facts.outcome,
                    score=facts.score,
                    reason_codes=facts.reason_codes,
                    same_device=past.device_id == event.device_id,
                    verdict=verdict.verdict if verdict else None,
                )
            )
        return CaseHistory(
            items=tuple(items),
            summary=summarize(items, devices),
            limit=limit,
            truncated=len(latest) > limit or len(entries) >= fetch,
        )

    async def suggest(
        self, event_id: UUID, *, requested_by: str, refresh: bool = False
    ) -> SuggestedOpinion:
        """The agent's opinion on the pending case of ``event_id`` (cached unless
        ``refresh``). Raises ``CaseNotFoundError`` and ``OpinionUnavailableError``."""
        entry = await self._pending(event_id)
        case = await self._case(entry)
        cached = None if refresh else await self._opinion(entry.audit_id)
        if cached is not None:
            opinion = CaseOpinion.model_validate(cached.payload["opinion"])
            return SuggestedOpinion(case, opinion, cached.proposal_id, cached.run_id, cached=True)
        if self.runner is None:
            msg = "no LLM configured: set AAO_LLM_BACKEND to fake or anthropic"
            raise RuntimeError(msg)
        event = AuthEvent.model_validate(entry.payload.get("event"))
        facts = DecisionFacts.from_audit(entry.audit_id, entry.timestamp, entry.payload)
        outcome = await self.runner.run(
            self.agent,
            await self._internal_context(event),
            {
                "facts": facts.model_dump(mode="json"),
                "subject_id": event.subject_id,
                "device_id": event.device_id,
            },
            requested_by=requested_by,
            subject_ref=subject_ref(entry.audit_id),
        )
        if outcome.run.status is not RunStatus.COMPLETED or not outcome.proposals:
            raise OpinionUnavailableError(outcome.run.status, outcome.run.run_id)
        proposal = outcome.proposals[-1]
        opinion = CaseOpinion.model_validate(proposal.payload["opinion"])
        return SuggestedOpinion(case, opinion, proposal.proposal_id, proposal.run_id, cached=False)

    async def decide(
        self, event_id: UUID, verdict: Verdict, *, reviewer: str, notes: str | None = None
    ) -> ReviewVerdict:
        """Record the reviewer's verdict on the pending case of ``event_id``. Notes are
        masked. The latest agent opinion, if any, is linked with its recommendation."""
        entry = await self._pending(event_id)
        event = AuthEvent.model_validate(entry.payload.get("event"))
        opinion = await self._opinion(entry.audit_id)
        decided_at = self.clock()
        record = ReviewVerdict(
            verdict_id=self.id_factory(),
            event_id=event_id,
            decision_audit_id=entry.audit_id,
            consumer_id=event.context.consumer_id,
            verdict=verdict,
            reviewer=reviewer,
            notes=mask(notes).text if notes else None,
            opinion_proposal_id=opinion.proposal_id if opinion else None,
            agent_recommendation=(
                CaseOpinion.model_validate(opinion.payload["opinion"]).recommendation
                if opinion
                else None
            ),
            decided_at=decided_at,
            late=is_late(recorded_deadline(entry.payload), decided_at),
        )
        await self.reviews.record(record)
        return record

    async def _pending(self, event_id: UUID) -> AuditEntry:
        """The latest manual_review decision of the event, if it still waits for a verdict."""
        entries = [
            e
            for e in await self.audit.for_event(event_id)
            if e.type == "decision" and _outcome(e) == "manual_review"
        ]
        if not entries:
            msg = f"no manual_review decision for event {event_id}"
            raise CaseNotFoundError(msg)
        latest = max(entries, key=lambda e: e.sequence)
        if await self.reviews.verdict_for(latest.audit_id) is not None:
            msg = f"event {event_id} was already reviewed"
            raise CaseNotFoundError(msg)
        return latest

    async def _case(self, entry: AuditEntry) -> PendingCase:
        facts = DecisionFacts.from_audit(entry.audit_id, entry.timestamp, entry.payload)
        event = AuthEvent.model_validate(entry.payload.get("event"))
        opinion = await self._opinion(entry.audit_id)
        return PendingCase(
            event_id=facts.event_id,
            decision_audit_id=entry.audit_id,
            decided_at=entry.timestamp,
            consumer_id=event.context.consumer_id,
            use_case=facts.use_case,
            score=facts.score,
            reason_codes=facts.reason_codes,
            opinion=CaseOpinion.model_validate(opinion.payload["opinion"]) if opinion else None,
            review_deadline=recorded_deadline(entry.payload),
        )

    async def _opinion(self, decision_audit_id: UUID) -> AgentProposal | None:
        proposal = await self.store.latest_proposal(
            self.agent.name, KIND, subject_ref(decision_audit_id)
        )
        if proposal is None or proposal.payload.get("agent_version") != self.agent.version:
            return None
        return proposal

    async def _internal_context(self, event: AuthEvent) -> ConsumptionContext:
        consumer = await self.consumers.get(INTERNAL_CONSUMER)
        if consumer is None:
            msg = f"internal consumer {INTERNAL_CONSUMER} is not registered"
            raise RuntimeError(msg)
        context = ConsumptionContext(
            consumer_id=consumer.consumer_id,
            cost_center=consumer.cost_center,
            business_unit=consumer.business_unit,
            use_case=event.context.use_case,
        )
        validate_context(context, consumer)
        return context


def _outcome(entry: AuditEntry) -> object:
    decision = entry.payload.get("decision")
    return decision.get("outcome") if isinstance(decision, dict) else None


def template_opinion(request: LlmRequest) -> str:
    """A deterministic opinion for the ``fake`` backend: fraud from strong reason codes."""
    data = json.loads(request.messages[-1].content.text)
    codes = set(data["decision"]["reason_codes"])
    strong = codes & {"DEVICE_EMULATOR", "FRAUD_FLAGS", "KYC_REJECTED", "SECURITY_FLOOR_BLOCK"}
    recommendation = "fraud" if strong else "inconclusive"
    evidence = [
        {"source": "decision", "fact": f"reason code {code}"} for code in sorted(codes)[:10]
    ] or [{"source": "decision", "fact": f"score {data['decision']['score']}"}]
    return json.dumps(
        {
            "recommendation": recommendation,
            "confidence": "medium" if strong else "low",
            "rationale": f"Sugestão automática a partir de {len(codes)} reason code(s).",
            "evidence": evidence,
        }
    )
