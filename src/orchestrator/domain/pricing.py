"""Price entries used to freeze unit costs into cost events (ADR-0003)."""

from pydantic import BaseModel

from orchestrator.domain.primitives import BRL, FROZEN, Identifier, VersionLabel


class PriceEntry(BaseModel):
    """Unit price of a billable item at a given provider, for one catalog version."""

    model_config = FROZEN

    item: Identifier
    provider: Identifier
    unit_cost_brl: BRL
    price_version: VersionLabel


class UnknownPriceError(LookupError):
    """No price is registered for an item/provider pair. Never bill a guessed price."""
