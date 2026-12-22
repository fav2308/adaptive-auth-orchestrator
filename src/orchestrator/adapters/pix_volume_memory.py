"""In-memory rolling Pix volume (local runs and unit tests); not shared across processes."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID


class InMemoryPixVolumeStore:
    def __init__(self) -> None:
        self._pix: dict[str, dict[UUID, tuple[datetime, Decimal]]] = {}

    async def total(self, subject_id: str, since: datetime, until: datetime) -> Decimal:
        return sum(
            (v for at, v in self._pix.get(subject_id, {}).values() if since < at <= until),
            Decimal(0),
        )

    async def count(self, subject_id: str, since: datetime, until: datetime) -> int:
        return sum(1 for at, _ in self._pix.get(subject_id, {}).values() if since < at <= until)

    async def add(self, subject_id: str, event_id: UUID, value_brl: Decimal, at: datetime) -> None:
        self._pix.setdefault(subject_id, {}).setdefault(event_id, (at, value_brl))
