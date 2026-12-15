"""Port: versioned catalog of unit prices for billable items (ADR-0003).

``price_for`` is synchronous on purpose: it runs in the decision's critical path, so
implementations answer from memory (the Postgres catalog is loaded and refreshed in the
background).
"""

from datetime import datetime
from typing import Protocol

from orchestrator.domain.pricing import PriceEntry


class PriceCatalog(Protocol):
    def price_for(self, item: str, provider: str, at: datetime) -> PriceEntry:
        """The price that applies at ``at``, or raise ``UnknownPriceError``."""
        ...
