"""Port: per-customer typing cadence baseline, online (ADR-0052 §4).

Holds behavioral biometrics (aggregates only: one ``interval_mean_ms`` per event). Nothing
else in the system stores them; every key expires when idle (``BASELINE_IDLE_TTL``).
"""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from orchestrator.domain.app_signals import TypedField


class BehaviorBaselineStore(Protocol):
    async def samples(self, subject_id: str, field: TypedField) -> tuple[int, ...]:
        """The customer's last samples for ``field``, oldest first, at most N. Errors propagate."""
        ...

    async def add(
        self,
        subject_id: str,
        field: TypedField,
        event_id: UUID,
        interval_mean_ms: int,
        at: datetime,
    ) -> None:
        """Add one event's sample, keep the last N and restart the idle TTL. Adding the same
        event again changes nothing. Errors propagate."""
        ...

    async def hold(
        self,
        event_id: UUID,
        subject_id: str,
        field: TypedField,
        interval_mean_ms: int,
        until: datetime,
    ) -> None:
        """Keep a step-up's sample aside until its challenge passes; gone after ``until``
        (the challenge's expiry). Errors propagate."""
        ...

    async def release(self, event_id: UUID, at: datetime) -> bool:
        """Add the sample held for ``event_id`` to its baseline; ``False`` when none is held
        (never held, expired or already released). Errors propagate."""
        ...

    async def erase(self, subject_id: str) -> None:
        """Delete every baseline of the customer (LGPD erasure). Errors propagate."""
        ...
