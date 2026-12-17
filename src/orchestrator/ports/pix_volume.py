"""Port: rolling Pix volume per subject, online (ADR-0028)."""

from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID


class PixVolumeStore(Protocol):
    async def total(self, subject_id: str, since: datetime, until: datetime) -> Decimal:
        """Sum of the subject's counted Pix in ``(since, until]``. Errors propagate."""
        ...

    async def add(self, subject_id: str, event_id: UUID, value_brl: Decimal, at: datetime) -> None:
        """Count a Pix. Adding the same event again changes nothing. Errors propagate."""
        ...
