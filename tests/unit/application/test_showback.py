from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from orchestrator.adapters.consumer_registry_memory import (
    SYNTHETIC_CONSUMERS,
    InMemoryConsumerRegistry,
)
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.application.showback import ShowbackService
from orchestrator.domain.consumer import ConsumerRejection
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory, UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from tests.factories import EVENT_ID, make_context

DEC = datetime(2026, 12, 10, 15, tzinfo=UTC)
CARDS, PIX = SYNTHETIC_CONSUMERS[0], SYNTHETIC_CONSUMERS[1]


def _cost(
    amount: str,
    *,
    consumer: str = "cards-app",
    cost_center: str = "CC-4120",
    item: str = "bureau_check",
    at: datetime = DEC,
    over: bool = False,
    use_case: UseCase = UseCase.LOGIN,
) -> CostEvent:
    return CostEvent(
        cost_event_id=uuid4(),
        context=make_context(consumer_id=consumer, cost_center=cost_center, use_case=use_case),
        category=CostCategory.ENRICHMENT,
        item=item,
        provider="sim",
        unit_cost_brl=Decimal(amount),
        cost_brl=Decimal(amount),
        price_version="synthetic-2026-12",
        triggered_by_event_id=EVENT_ID,
        timestamp=at,
        over_budget=over,
    )


async def _service(*consumers: object) -> ShowbackService:
    ledger = InMemoryCostLedger()
    await ledger.append(
        [
            _cost("0.35"),
            _cost("0.35", over=True),
            _cost("0.08", item="device_fingerprint"),
            _cost("0.35", consumer="cards-web", use_case=UseCase.CREDIT_REQUEST),
            _cost("9", consumer="pix-app", cost_center="CC-3300"),  # other cost center
            _cost("7", at=datetime(2026, 11, 30, 12, tzinfo=UTC)),  # other month
        ]
    )
    registry = InMemoryConsumerRegistry(consumers or (CARDS, PIX))  # type: ignore[arg-type]
    return ShowbackService(costs=ledger, consumers=registry, clock=lambda: DEC)


async def test_report_is_scoped_to_the_callers_cost_center_and_month() -> None:
    sibling = CARDS.model_copy(update={"consumer_id": "cards-web", "monthly_budget_brl": 50})
    service = await _service(CARDS, sibling, PIX)
    report = await service.report("cards-app")  # default period: the clock's month
    assert (report.period, report.cost_center, report.business_unit) == (
        "2026-12",
        "CC-4120",
        "cards",
    )
    assert [
        (ln.consumer_id, ln.item, ln.events, ln.total_brl, ln.over_budget_brl)
        for ln in report.lines
    ] == [
        ("cards-app", "bureau_check", 2, Decimal("0.70"), Decimal("0.35")),
        ("cards-app", "device_fingerprint", 1, Decimal("0.08"), Decimal(0)),
        ("cards-web", "bureau_check", 1, Decimal("0.35"), Decimal(0)),
    ]
    assert report.spent_brl == Decimal("1.13")
    assert report.budget_brl == CARDS.monthly_budget_brl + 50

    november = await service.report("cards-app", "2026-11")
    assert november.spent_brl == Decimal(7)
    pix = await service.report("pix-app")
    assert [ln.consumer_id for ln in pix.lines] == ["pix-app"]


async def test_unknown_or_inactive_consumer_is_refused() -> None:
    service = await _service(CARDS.model_copy(update={"active": False}))
    with pytest.raises(ConsumerRejectedError) as unknown:
        await service.report("ghost-app")
    assert unknown.value.code == ConsumerRejection.UNKNOWN_CONSUMER
    with pytest.raises(ConsumerRejectedError) as inactive:
        await service.report("cards-app")
    assert inactive.value.code == ConsumerRejection.CONSUMER_INACTIVE
