"""Port: rolling Pix volume and count per subject, online (ADR-0028, ADR-0052)."""

from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID


class PixVolumeStore(Protocol):
    async def total(self, subject_id: str, since: datetime, until: datetime) -> Decimal:
        """Sum of the subject's counted Pix in ``(since, until]``. Errors propagate."""
        ...

    async def count(self, subject_id: str, since: datetime, until: datetime) -> int:
        """How many counted Pix the subject made in ``(since, until]`` (``PIX_VELOCITY_1H``,
        ADR-0052). Errors propagate."""
        ...

    async def add(self, subject_id: str, event_id: UUID, value_brl: Decimal, at: datetime) -> None:
        """Count a Pix. Adding the same event again changes nothing. Errors propagate."""
        ...
