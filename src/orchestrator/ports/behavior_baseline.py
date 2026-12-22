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
        hold_id: UUID,
        subject_id: str,
        field: TypedField,
        interval_mean_ms: int,
        until: datetime,
        *,
        event_id: UUID | None = None,
    ) -> None:
        """Keep a step-up's sample aside, under its challenge's id, until that challenge
        passes; gone after ``until`` (the challenge's expiry). ``event_id`` is the sample's
        event (default ``hold_id``), so the event still counts once. Errors propagate."""
        ...

    async def release(self, hold_id: UUID, at: datetime) -> bool:
        """Add the sample held under ``hold_id`` to its baseline, once; ``False`` when none is
        held (never held, expired at ``at``, erased or already released). Errors propagate."""
        ...

    async def erase(self, subject_id: str) -> None:
        """Delete every baseline and held sample of the customer (LGPD erasure). Errors
        propagate."""
        ...
