"""Read-only views over the append-only facts, for the local inspection page."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, JsonValue

from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.agents import AgentRun, RunStatus
from orchestrator.domain.audit import AuditEntry, verify_chain
from orchestrator.domain.budget import budget_period
from orchestrator.domain.challenge import derive_state, final_outcome
from orchestrator.domain.cost import CostSummaryRow
from orchestrator.domain.shadow import payload_divergence
from orchestrator.domain.showback import ShowbackReport, build_report
from orchestrator.ports.agent_store import AgentStore
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.challenge_store import ChallengeStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.cost_ledger import CostLedger

DECISION_AUDIT_TYPE = "decision"
_VERIFY_PAGE = 1000


class DecisionView(BaseModel):
    sequence: int
    recorded_at: str
    event_id: str
    consumer_id: str
    cost_center: str
    use_case: str
    value_brl: str | None
    score: int | None
    confidence: float | None
    outcome: str | None
    required_assurance: int | None
    selected_factor: str | None
    reason_codes: list[str]
    enrichment_cost_brl: str | None
    estimated_total_cost_brl: str | None
    policy_version: str | None = None
    challenge_id: str | None = None
    #: Shadow policy result (audit only): version, outcome and whether it diverges.
    shadow_policy_version: str | None = None
    shadow_outcome: str | None = None
    shadow_required_assurance: str | None = None
    shadow_diverges: bool | None = None
    #: Full shadow path (ADR-0029): factor, final codes, how it diverges, or why it failed.
    shadow_selected_factor: str | None = None
    shadow_reason_codes: list[str] = []
    shadow_divergence_kind: str | None = None
    shadow_error: str | None = None
    #: Scorer v2 in shadow (audit only, ADR-0016).
    shadow_scorer_version: str | None = None
    shadow_score: int | None = None
    shadow_score_outcome: str | None = None
    shadow_score_required_assurance: str | None = None
    shadow_score_diverges: bool | None = None
    shadow_score_reason_codes: list[str] = []
    #: Face enrollment lookup (ADR-0027) and its bureau provenance (ADR-0031).
    face_enrolled: bool | None = None
    face_bureau_checked_at: str | None = None
    #: When the verdict on a held Pix is due (ADR-0034); with none by then, it is denied.
    review_deadline: str | None = None


class CostReport(BaseModel):
    rows: list[CostSummaryRow]
    total_brl: Decimal
    events: int


class AgentRunView(BaseModel):
    run_id: str
    agent: str
    agent_version: str
    status: str
    trigger: str
    requested_by: str
    subject_ref: str | None
    consumer_id: str
    cost_center: str
    use_case: str
    started_at: str
    duration_ms: int
    llm_calls: int
    tool_calls: int
    tokens: int
    cost_brl: Decimal
    error: str | None


def _run_view(run: AgentRun) -> AgentRunView:
    return AgentRunView(
        run_id=str(run.run_id),
        agent=run.agent,
        agent_version=run.agent_version,
        status=run.status.value,
        trigger=run.trigger.value,
        requested_by=run.requested_by,
        subject_ref=run.subject_ref,
        consumer_id=run.context.consumer_id,
        cost_center=run.context.cost_center,
        use_case=run.context.use_case.value,
        started_at=run.started_at.isoformat(),
        duration_ms=int((run.finished_at - run.started_at).total_seconds() * 1000),
        llm_calls=run.usage.llm_calls,
        tool_calls=run.usage.tool_calls,
        tokens=run.usage.tokens,
        cost_brl=run.usage.cost_brl,
        error=run.error,
    )


class AgentCostRow(BaseModel):
    agent: str
    runs: int = 0
    completed: int = 0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_brl: Decimal = Decimal("0.0000")


class AgentCostReport(BaseModel):
    #: How many recent runs the report covers.
    runs: int
    by_agent: list[AgentCostRow]
    by_cost_center: dict[str, Decimal]
    total_brl: Decimal


class ChainStatus(BaseModel):
    valid: bool
    entries: int


def _get(data: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _view(entry: AuditEntry) -> DecisionView:
    p: dict[str, JsonValue] = entry.payload
    divergence = payload_divergence(p)
    return DecisionView(
        sequence=entry.sequence,
        recorded_at=entry.timestamp.isoformat(),
        event_id=str(entry.event_id),
        consumer_id=_get(p, "event", "context", "consumer_id") or "?",
        cost_center=_get(p, "event", "context", "cost_center") or "?",
        use_case=_get(p, "event", "context", "use_case") or "?",
        value_brl=_get(p, "event", "value_brl"),
        score=_get(p, "assessment", "score"),
        confidence=_get(p, "assessment", "confidence"),
        outcome=_get(p, "decision", "outcome"),
        required_assurance=_get(p, "decision", "required_assurance"),
        selected_factor=_get(p, "decision", "selected_factor"),
        reason_codes=list(_get(p, "decision", "reason_codes") or []),
        enrichment_cost_brl=_get(p, "cost_estimate", "enrichment_cost_brl"),
        estimated_total_cost_brl=_get(p, "cost_estimate", "estimated_total_cost_brl"),
        policy_version=_get(p, "decision", "policy_version"),
        challenge_id=_get(p, "challenge_id"),
        shadow_policy_version=_get(p, "shadow", "policy_version"),
        shadow_outcome=_get(p, "shadow", "outcome"),
        shadow_required_assurance=_get(p, "shadow", "required_assurance"),
        shadow_diverges=_get(p, "shadow", "diverges"),
        shadow_selected_factor=_get(p, "shadow", "selected_factor"),
        shadow_reason_codes=list(_get(p, "shadow", "reason_codes") or []),
        shadow_divergence_kind=divergence.value if divergence else None,
        shadow_error=_get(p, "shadow", "error"),
        shadow_scorer_version=_get(p, "shadow_score", "scorer_version"),
        shadow_score=_get(p, "shadow_score", "score"),
        shadow_score_outcome=_get(p, "shadow_score", "outcome"),
        shadow_score_required_assurance=_get(p, "shadow_score", "required_assurance"),
        shadow_score_diverges=_get(p, "shadow_score", "diverges"),
        shadow_score_reason_codes=list(_get(p, "shadow_score", "reason_codes") or []),
        face_enrolled=_get(p, "face_enrollment", "enrolled"),
        face_bureau_checked_at=_get(p, "face_enrollment", "bureau_checked_at"),
        review_deadline=_get(p, "review_deadline"),
    )


class ChallengeView(BaseModel):
    """Current state of a challenge, derived from its append-only attempts."""

    challenge_id: str
    event_id: str
    consumer_id: str
    cost_center: str
    use_case: str
    created_at: str
    expires_at: str
    required_assurance: str
    initial_factor: str
    active_factor: str
    status: str
    final_outcome: str | None
    dispatched: bool
    dispatches_sent: int
    remaining_attempts: int
    attempts: list[dict[str, str]]
    reason_codes: list[str]


@dataclass(frozen=True)
class InspectionService:
    audit: AuditLog
    costs: CostLedger
    challenges: ChallengeStore
    consumers: ConsumerRegistry
    clock: Clock = field(default=utc_now)
    #: Agent runs and proposals (Phase 3); ``None``: the agent views are empty.
    agents: AgentStore | None = None

    async def agent_runs(self, limit: int = 50, agent: str | None = None) -> list[AgentRunView]:
        """The most recent agent runs, newest first."""
        if self.agents is None:
            return []
        return [_run_view(r) for r in await self.agents.recent_runs(limit, agent)]

    async def agent_run(self, run_id: UUID) -> dict[str, JsonValue] | None:
        """One run with its steps and proposals (masked, as recorded)."""
        run = await self.agents.run(run_id) if self.agents else None
        if run is None or self.agents is None:
            return None
        proposals = await self.agents.proposals(run_id)
        return {
            "run": run.model_dump(mode="json"),
            "proposals": [p.model_dump(mode="json") for p in proposals],
        }

    async def agent_costs(self, limit: int = 500) -> AgentCostReport:
        """LLM use and cost of the last ``limit`` runs, by agent and by cost center."""
        runs = await self.agents.recent_runs(limit) if self.agents else ()
        by_agent: dict[str, AgentCostRow] = {}
        by_center: dict[str, Decimal] = {}
        for run in runs:
            row = by_agent.setdefault(run.agent, AgentCostRow(agent=run.agent))
            row.runs += 1
            row.completed += run.status is RunStatus.COMPLETED
            row.llm_calls += run.usage.llm_calls
            row.input_tokens += run.usage.input_tokens
            row.output_tokens += run.usage.output_tokens
            row.cost_brl += run.usage.cost_brl
            center = run.context.cost_center
            by_center[center] = by_center.get(center, Decimal(0)) + run.usage.cost_brl
        return AgentCostReport(
            runs=len(runs),
            by_agent=sorted(by_agent.values(), key=lambda r: r.agent),
            by_cost_center=dict(sorted(by_center.items())),
            total_brl=sum(by_center.values(), Decimal("0.0000")),
        )

    async def recent_decisions(self, limit: int = 50) -> list[DecisionView]:
        entries = await self.audit.recent(limit=limit, type=DECISION_AUDIT_TYPE)
        return [_view(e) for e in entries]

    async def recent_challenges(self, limit: int = 50) -> list[ChallengeView]:
        """Challenges opened by the most recent decisions, newest first."""
        entries = await self.audit.recent(limit=limit, type=DECISION_AUDIT_TYPE)
        now = self.clock()
        views: list[ChallengeView] = []
        for entry in entries:
            challenge_id = _get(entry.payload, "challenge_id")
            if not challenge_id:
                continue
            challenge = await self.challenges.get(UUID(challenge_id))
            if challenge is None:  # pragma: no cover - written atomically with the decision
                continue
            attempts = list(await self.challenges.attempts(challenge.challenge_id))
            state = derive_state(challenge, attempts, now)
            outcome = final_outcome(challenge, state)
            views.append(
                ChallengeView(
                    challenge_id=str(challenge.challenge_id),
                    event_id=str(challenge.event_id),
                    consumer_id=challenge.context.consumer_id,
                    cost_center=challenge.context.cost_center,
                    use_case=challenge.context.use_case.value,
                    created_at=challenge.created_at.isoformat(),
                    expires_at=challenge.expires_at.isoformat(),
                    required_assurance=challenge.required_assurance.name.lower(),
                    initial_factor=challenge.initial_factor.value,
                    active_factor=state.active_factor.value,
                    status=state.status.value,
                    final_outcome=outcome.value if outcome else None,
                    dispatched=state.dispatched,
                    dispatches_sent=state.dispatches_sent,
                    remaining_attempts=state.remaining_attempts,
                    attempts=[
                        {"kind": a.kind.value, "factor": a.factor.value, "result": a.result.value}
                        for a in attempts
                    ],
                    reason_codes=list(state.reason_codes),
                )
            )
        return views

    async def budgets(self, period: str | None = None) -> list[ShowbackReport]:
        """Showback of every registered cost center for one month (FinOps view)."""
        month = period or budget_period(self.clock())
        alerts = await self.costs.budget_alerts(month)
        return [
            build_report(
                period=month,
                cost_center=cost_center,
                business_unit=business_unit,
                budget=await self.consumers.budget_for(cost_center),
                lines=await self.costs.showback(cost_center, month),
                alerts=alerts,
            )
            for cost_center, business_unit in await self.consumers.cost_centers()
        ]

    async def decision_detail(self, event_id: UUID) -> list[AuditEntry]:
        return list(await self.audit.for_event(event_id))

    async def cost_report(self) -> CostReport:
        rows = list(await self.costs.summary())
        return CostReport(
            rows=rows,
            total_brl=sum((r.total_brl for r in rows), Decimal(0)).quantize(Decimal("0.0001")),
            events=sum(r.events for r in rows),
        )

    async def verify_audit_chain(self) -> ChainStatus:
        """Re-verify the whole chain from the genesis, page by page."""
        entries: list[AuditEntry] = []
        sequence = 1
        while True:
            page = await self.audit.read(from_sequence=sequence, limit=_VERIFY_PAGE)
            entries.extend(page)
            if len(page) < _VERIFY_PAGE:
                break
            sequence += _VERIFY_PAGE
        return ChainStatus(valid=verify_chain(entries), entries=len(entries))
