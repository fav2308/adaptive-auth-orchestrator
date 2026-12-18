"""Overview of the operator dashboard, one per role (ADR-0046).

Read-only over the append-only stores: the review queue and verdicts for analysts, the
ledger and the decision outcomes for FinOps. Counts only: no subject, device or consumer
personal data leaves this service.
"""

from dataclasses import dataclass

from orchestrator.application.clock import Clock, utc_now
from orchestrator.application.operations import FinopsService
from orchestrator.application.review_status import ReviewStatusUnavailableError
from orchestrator.domain.budget import budget_period, period_bounds
from orchestrator.domain.overview import (
    DEFAULT_WINDOW_DAYS,
    QUEUE_SCAN_LIMIT,
    VERDICT_SCAN_LIMIT,
    AnalystOverview,
    FinopsOverview,
    finops_overview,
    outcome_mix,
    queue_health,
    verdict_stats,
    window,
)
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.review_store import ReviewStore


@dataclass(frozen=True)
class OverviewService:
    audit: AuditLog
    costs: CostLedger
    finops: FinopsService
    #: ``None`` without a review store: the analyst overview answers 503.
    reviews: ReviewStore | None = None
    clock: Clock = utc_now

    async def analyst(self, days: int = DEFAULT_WINDOW_DAYS) -> AnalystOverview:
        if self.reviews is None:
            raise ReviewStatusUnavailableError
        now = self.clock()
        since, until = window(now, days)
        pending = await self.reviews.pending(QUEUE_SCAN_LIMIT, now=now)
        verdicts = await self.reviews.verdicts(since, until, VERDICT_SCAN_LIMIT)
        return AnalystOverview(
            generated_at=now,
            window_days=days,
            since=since,
            until=until,
            queue=queue_health(pending, now),
            verdicts=verdict_stats(verdicts, since, until),
            decisions=outcome_mix(await self.audit.outcome_counts(since, until)),
        )

    async def finops_month(self, period: str | None = None) -> FinopsOverview:
        now = self.clock()
        month = period or budget_period(now)
        start, end = period_bounds(month)
        until = min(end, max(start, now))
        showback = await self.finops.showback(month)
        return finops_overview(
            period=month,
            now=now,
            spent=showback.spent_brl,
            budget=showback.budget_brl,
            by_day=await self.costs.daily_spend(month),
            outcomes=await self.audit.outcome_counts(start, until),
            challenges_passed=await self.audit.passed_challenges(start, until),
        )
