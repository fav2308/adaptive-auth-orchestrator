"""Authentication event: the input of a decision."""

from decimal import Decimal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, model_validator

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import Channel, UseCase
from orchestrator.domain.primitives import BRL, FROZEN, Identifier

#: Use cases that move money and therefore must carry a value.
VALUE_REQUIRED_USE_CASES: frozenset[UseCase] = frozenset({UseCase.PIX})


class AuthEvent(BaseModel):
    """An authentication-relevant event submitted by a consumer.

    ``subject_id`` is a pseudonymous identifier; raw personal data never enters the domain.
    """

    model_config = FROZEN

    event_id: UUID
    idempotency_key: Identifier
    context: ConsumptionContext
    channel: Channel
    subject_id: Identifier
    device_id: Identifier
    value_brl: BRL | None = None
    timestamp: AwareDatetime

    @model_validator(mode="after")
    def _value_rules(self) -> "AuthEvent":
        use_case = self.context.use_case
        if use_case in VALUE_REQUIRED_USE_CASES and self.value_brl is None:
            msg = f"value_brl is required for use_case={use_case}"
            raise ValueError(msg)
        if self.value_brl is not None and self.value_brl == Decimal(0):
            msg = "value_brl must be positive when provided"
            raise ValueError(msg)
        return self
