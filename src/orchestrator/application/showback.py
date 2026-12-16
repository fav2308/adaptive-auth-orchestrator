"""Showback use case: the report of the caller's cost center for one budget month."""

from dataclasses import dataclass

from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.budget import budget_period
from orchestrator.domain.consumer import ConsumerRejection
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.showback import ShowbackReport, build_report
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.cost_ledger import CostLedger


@dataclass
class ShowbackService:
    costs: CostLedger
    consumers: ConsumerRegistry
    clock: Clock = utc_now

    async def report(self, consumer_id: str, period: str | None = None) -> ShowbackReport:
        """Scoped to the cost center of ``consumer_id`` (the authenticated caller)."""
        consumer = await self.consumers.get(consumer_id)
        if consumer is None:
            raise ConsumerRejectedError(
                ConsumerRejection.UNKNOWN_CONSUMER, "consumer is not registered"
            )
        if not consumer.active:
            raise ConsumerRejectedError(ConsumerRejection.CONSUMER_INACTIVE, "consumer is inactive")
        month = period or budget_period(self.clock())
        return build_report(
            period=month,
            cost_center=consumer.cost_center,
            business_unit=consumer.business_unit,
            budget=await self.consumers.budget_for(consumer.cost_center),
            lines=await self.costs.showback(consumer.cost_center, month),
            alerts=await self.costs.budget_alerts(month),
        )
