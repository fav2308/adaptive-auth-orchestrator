"""Operator use cases behind ``/ops`` (ADR-0038, ADR-0039): FinOps and the review desk.

FinOps reads the spend of **every** cost center; consumers keep seeing only their own
(``/v1/showback``). The review desk lists manual-review cases by deadline, shows the facts of
the decision, asks the case-review agent for an opinion and records the analyst's verdict.
The agent suggests; the analyst decides. Who acted is the operator id of the key, never a name
sent by the client. Writes are idempotent per operator and key.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, JsonValue

from orchestrator.agents.case_review import CaseReviewService, PendingCase
from orchestrator.agents.explainer import cached_explanation
from orchestrator.application.clock import Clock, utc_now
from orchestrator.application.idempotency import IdempotentResult, run_idempotent
from orchestrator.application.identity import IdentityService
from orchestrator.application.inspection import AgentCostReport, agent_cost_report
from orchestrator.application.showback import UNREGISTERED, showback_all
from orchestrator.domain.budget import budget_period
from orchestrator.domain.case_history import DEFAULT_LIMIT, CaseHistory
from orchestrator.domain.cost_series import CostExplorerReport, cost_explorer
from orchestrator.domain.errors import DomainError
from orchestrator.domain.explanation import DecisionFacts, Explanation
from orchestrator.domain.operator import Operator
from orchestrator.domain.pix_review import is_late
from orchestrator.domain.review import CaseOpinion, Verdict
from orchestrator.domain.score_breakdown import ScoreBreakdown
from orchestrator.domain.showback import ShowbackReport
from orchestrator.ports.agent_store import AgentStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.idempotency import IdempotencyStore

_ZERO = Decimal("0.0000")


class OpinionDisabledError(DomainError):
    """No LLM backend: the agent cannot be asked (``AAO_LLM_BACKEND`` is ``off``)."""

    code = "OPINION_DISABLED"


class OpsShowback(BaseModel):
    period: str
    spent_brl: Decimal
    budget_brl: Decimal
    cost_centers: list[ShowbackReport]


@dataclass
class FinopsService:
    costs: CostLedger
    consumers: ConsumerRegistry
    agents: AgentStore | None
    clock: Clock = utc_now

    async def showback(self, period: str | None = None) -> OpsShowback:
        month = period or budget_period(self.clock())
        reports = await showback_all(self.costs, self.consumers, month)
        return OpsShowback(
            period=month,
            spent_brl=sum((r.spent_brl for r in reports), _ZERO),
            budget_brl=sum((r.budget_brl or _ZERO for r in reports), _ZERO),
            cost_centers=reports,
        )

    async def cost_explorer(self, period: str | None = None) -> CostExplorerReport:
        """A month day by day: per category, per cost center with its forecast, per item
        (ADR-0047). Every cost center that has consumers or spend is in it."""
        now = self.clock()
        month = period or budget_period(now)
        rows = await self.costs.daily_costs(month)
        units = dict(await self.consumers.cost_centers())
        for row in rows:
            units.setdefault(row.cost_center, UNREGISTERED)
        centers = {cc: (unit, await self.consumers.budget_for(cc)) for cc, unit in units.items()}
        return cost_explorer(period=month, now=now, rows=rows, centers=centers)

    async def llm_costs(self, limit: int = 500) -> AgentCostReport:
        """LLM use and cost of the last ``limit`` agent runs, by agent and cost center."""
        return agent_cost_report(await self.agents.recent_runs(limit) if self.agents else ())


class CaseSummary(BaseModel):
    event_id: UUID
    decided_at: datetime
    consumer_id: str
    use_case: str
    score: int
    reason_codes: list[str]
    #: A held Pix's deadline (ADR-0034); after it the Pix stays denied and a verdict is late.
    review_deadline: datetime | None
    deadline_passed: bool
    opinion: CaseOpinion | None


class CaseDetail(BaseModel):
    case: CaseSummary
    facts: DecisionFacts
    #: The explanation already generated for this decision, if any (never generated here).
    explanation: Explanation | None
    #: Points per scorer rule, recomputed from the snapshot; ``None`` if not reproducible.
    score_breakdown: ScoreBreakdown | None = None
    #: The customer's CPF as people see it (``***.456.789-**``); ``None``: none was sent.
    masked_cpf: str | None = None


class OpinionResult(BaseModel):
    event_id: UUID
    opinion: CaseOpinion
    cached: bool
    run_id: UUID
    proposal_id: UUID
    requested_by: str


class VerdictResult(BaseModel):
    verdict_id: UUID
    event_id: UUID
    verdict: Verdict
    reviewer: str
    decided_at: datetime
    agent_recommendation: Verdict | None
    agreed_with_agent: bool | None
    late: bool


@dataclass
class ReviewDesk:
    reviews: CaseReviewService
    idempotency: IdempotencyStore
    clock: Clock = utc_now
    #: Shows the customer's masked CPF on the case (ADR-0051); ``None``: never shown.
    identity: IdentityService | None = None

    async def queue(self, limit: int = 50) -> list[CaseSummary]:
        """Live deadlines first, earliest first; then the rest, oldest first (ADR-0034)."""
        now = self.clock()
        return [self._summary(c, now) for c in await self.reviews.queue(limit)]

    async def case(self, event_id: UUID) -> CaseDetail:
        case, facts = await self.reviews.pending_case(event_id)
        return CaseDetail(
            case=self._summary(case, self.clock()),
            facts=facts,
            explanation=await cached_explanation(self.reviews.store, case.decision_audit_id),
            score_breakdown=await self.reviews.score_breakdown(event_id),
            masked_cpf=await self._masked_cpf(case.consumer_id, event_id),
        )

    async def _masked_cpf(self, consumer_id: str, event_id: UUID) -> str | None:
        if self.identity is None:
            return None
        subject = await self.reviews.subject_of(event_id)
        return await self.identity.masked_cpf(consumer_id, subject)

    async def history(self, event_id: UUID, limit: int = DEFAULT_LIMIT) -> CaseHistory:
        return await self.reviews.history(event_id, limit)

    async def request_opinion(
        self, operator: Operator, event_id: UUID, key: str, *, refresh: bool = False
    ) -> IdempotentResult:
        if self.reviews.runner is None:
            msg = "no LLM configured: set AAO_LLM_BACKEND to fake or anthropic"
            raise OpinionDisabledError(msg)

        async def ask() -> dict[str, JsonValue]:
            suggested = await self.reviews.suggest(
                event_id, requested_by=operator.operator_id, refresh=refresh
            )
            return OpinionResult(
                event_id=event_id,
                opinion=suggested.opinion,
                cached=suggested.cached,
                run_id=suggested.run_id,
                proposal_id=suggested.proposal_id,
                requested_by=operator.operator_id,
            ).model_dump(mode="json")

        return await run_idempotent(
            self.idempotency,
            scope=_scope(operator),
            key=key,
            request={"op": "opinion", "event_id": str(event_id), "refresh": refresh},
            operation=ask,
        )

    async def record_verdict(
        self,
        operator: Operator,
        event_id: UUID,
        verdict: Verdict,
        key: str,
        notes: str | None = None,
    ) -> IdempotentResult:
        async def decide() -> dict[str, JsonValue]:
            record = await self.reviews.decide(
                event_id, verdict, reviewer=operator.operator_id, notes=notes
            )
            return VerdictResult(
                verdict_id=record.verdict_id,
                event_id=record.event_id,
                verdict=record.verdict,
                reviewer=record.reviewer,
                decided_at=record.decided_at,
                agent_recommendation=record.agent_recommendation,
                agreed_with_agent=record.agreed_with_agent,
                late=record.late,
            ).model_dump(mode="json")

        return await run_idempotent(
            self.idempotency,
            scope=_scope(operator),
            key=key,
            request={
                "op": "verdict",
                "event_id": str(event_id),
                "verdict": verdict.value,
                "notes": notes,
            },
            operation=decide,
        )

    @staticmethod
    def _summary(case: PendingCase, now: datetime) -> CaseSummary:
        deadline = case.review_deadline
        return CaseSummary(
            event_id=case.event_id,
            decided_at=case.decided_at,
            consumer_id=case.consumer_id,
            use_case=case.use_case,
            score=case.score,
            reason_codes=list(case.reason_codes),
            review_deadline=deadline,
            deadline_passed=is_late(deadline, now),
            opinion=case.opinion,
        )


def _scope(operator: Operator) -> str:
    """Idempotency keys are per operator, apart from every consumer's keys."""
    return f"ops:{operator.operator_id}"
