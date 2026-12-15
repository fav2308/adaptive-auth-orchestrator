"""Port: catalog of unit prices for billable items (versioned in Phase 2)."""

from typing import Protocol

from orchestrator.domain.pricing import PriceEntry


class PriceCatalog(Protocol):
    def price_for(self, item: str, provider: str) -> PriceEntry:
        """Return the current price or raise ``UnknownPriceError``."""
        ...
