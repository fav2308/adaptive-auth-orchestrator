"""In-memory consumer registry with synthetic seed data (public repo: no real data)."""

from collections.abc import Iterable
from decimal import Decimal

from orchestrator.domain.consumer import Consumer
from orchestrator.domain.enums import UseCase


class InMemoryConsumerRegistry:
    def __init__(self, consumers: Iterable[Consumer]) -> None:
        self._consumers: dict[str, Consumer] = {}
        for consumer in consumers:
            if consumer.consumer_id in self._consumers:
                msg = f"duplicate consumer_id {consumer.consumer_id!r}"
                raise ValueError(msg)
            self._consumers[consumer.consumer_id] = consumer

    async def get(self, consumer_id: str) -> Consumer | None:
        return self._consumers.get(consumer_id)


#: Synthetic consumers mirroring the showback example in docs/product/metrics.md.
SYNTHETIC_CONSUMERS: tuple[Consumer, ...] = (
    Consumer(
        consumer_id="cards-app",
        cost_center="CC-4120",
        business_unit="cards",
        allowed_use_cases=frozenset({UseCase.LOGIN, UseCase.CREDIT_REQUEST}),
        monthly_budget_brl=Decimal("50000.00"),
    ),
    Consumer(
        consumer_id="pix-app",
        cost_center="CC-3300",
        business_unit="payments",
        allowed_use_cases=frozenset({UseCase.LOGIN, UseCase.PIX}),
        monthly_budget_brl=Decimal("80000.00"),
    ),
    Consumer(
        consumer_id="registry-app",
        cost_center="CC-2210",
        business_unit="registry",
        allowed_use_cases=frozenset({UseCase.PROFILE_CHANGE}),
        monthly_budget_brl=Decimal("20000.00"),
    ),
)


def synthetic_registry() -> InMemoryConsumerRegistry:
    return InMemoryConsumerRegistry(SYNTHETIC_CONSUMERS)
