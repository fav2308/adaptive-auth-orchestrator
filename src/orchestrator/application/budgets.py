"""Budgets the journal checks cost events against (FR-10, product decision C)."""

from collections.abc import Sequence
from decimal import Decimal

from orchestrator.domain.cost import CostEvent
from orchestrator.ports.consumer_registry import ConsumerRegistry


async def budgets_for(
    consumers: ConsumerRegistry, events: Sequence[CostEvent]
) -> dict[str, Decimal | None]:
    """Monthly budget of each cost center billed by ``events``."""
    centers = sorted({e.context.cost_center for e in events})
    return {c: await consumers.budget_for(c) for c in centers}
