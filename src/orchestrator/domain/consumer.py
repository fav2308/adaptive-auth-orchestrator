"""Consumer registry entity and consumption-context validation (FR-1, ADR-0003)."""

from enum import StrEnum

from pydantic import BaseModel, Field

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from orchestrator.domain.primitives import BRL, FROZEN, Identifier


class ConsumerRejection(StrEnum):
    UNKNOWN_CONSUMER = "UNKNOWN_CONSUMER"
    CONSUMER_INACTIVE = "CONSUMER_INACTIVE"
    COST_CENTER_MISMATCH = "COST_CENTER_MISMATCH"
    BUSINESS_UNIT_MISMATCH = "BUSINESS_UNIT_MISMATCH"
    USE_CASE_NOT_ALLOWED = "USE_CASE_NOT_ALLOWED"


class Consumer(BaseModel):
    """A registered journey owner that may call the orchestrator and pays for it."""

    model_config = FROZEN

    consumer_id: Identifier
    cost_center: Identifier
    business_unit: Identifier
    allowed_use_cases: frozenset[UseCase] = Field(min_length=1)
    monthly_budget_brl: BRL
    active: bool = True


def validate_context(context: ConsumptionContext, consumer: Consumer | None) -> Consumer:
    """Accept the context only if it matches a registered, active consumer.

    The declared ``cost_center`` and ``business_unit`` must match the registry so a caller
    cannot push its cost onto someone else's cost center.
    """
    if consumer is None:
        raise ConsumerRejectedError(
            ConsumerRejection.UNKNOWN_CONSUMER,
            f"consumer {context.consumer_id!r} is not registered",
        )
    if not consumer.active:
        raise ConsumerRejectedError(
            ConsumerRejection.CONSUMER_INACTIVE, f"consumer {consumer.consumer_id!r} is inactive"
        )
    if context.cost_center != consumer.cost_center:
        raise ConsumerRejectedError(
            ConsumerRejection.COST_CENTER_MISMATCH,
            "cost_center does not match the consumer registry",
        )
    if context.business_unit != consumer.business_unit:
        raise ConsumerRejectedError(
            ConsumerRejection.BUSINESS_UNIT_MISMATCH,
            "business_unit does not match the consumer registry",
        )
    if context.use_case not in consumer.allowed_use_cases:
        raise ConsumerRejectedError(
            ConsumerRejection.USE_CASE_NOT_ALLOWED,
            f"use_case {context.use_case} is not allowed for consumer {consumer.consumer_id!r}",
        )
    return consumer
