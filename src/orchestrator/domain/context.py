"""Consumption context carried by every request (CLAUDE.md rule 3, ADR-0003)."""

from pydantic import BaseModel

from orchestrator.domain.enums import UseCase
from orchestrator.domain.primitives import FROZEN, Identifier


class ConsumptionContext(BaseModel):
    """Who triggered the event and who pays for it."""

    model_config = FROZEN

    consumer_id: Identifier
    cost_center: Identifier
    business_unit: Identifier
    use_case: UseCase
