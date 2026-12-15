"""Cost event: a first-class, append-only fact (CLAUDE.md rule 4, ADR-0003)."""

from decimal import Decimal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import CostCategory
from orchestrator.domain.primitives import BRL, FROZEN, Identifier, VersionLabel


class CostEvent(BaseModel):
    """One billable call, priced at write time and attributed to the triggering consumer.

    ``unit_cost_brl`` and ``price_version`` are frozen copies of the catalog entry used,
    so later catalog changes never rewrite history.
    """

    model_config = FROZEN

    cost_event_id: UUID
    context: ConsumptionContext
    category: CostCategory
    item: Identifier
    provider: Identifier
    quantity: int = Field(default=1, ge=1)
    unit_cost_brl: BRL
    cost_brl: BRL
    price_version: VersionLabel
    triggered_by_event_id: UUID
    timestamp: AwareDatetime
    #: Set at write time when this event took its cost center above the monthly budget.
    #: Informational only: it never changes a decision (product decision C).
    over_budget: bool = False

    @model_validator(mode="after")
    def _cost_matches_unit_price(self) -> "CostEvent":
        expected = self.unit_cost_brl * Decimal(self.quantity)
        if self.cost_brl != expected:
            msg = f"cost_brl {self.cost_brl} != unit_cost_brl x quantity ({expected})"
            raise ValueError(msg)
        return self


class CostSummaryRow(BaseModel):
    """Showback line: total attributed cost per cost center and billable item."""

    model_config = FROZEN

    cost_center: Identifier
    business_unit: Identifier
    category: CostCategory
    item: Identifier
    events: int = Field(ge=0)
    total_brl: BRL
