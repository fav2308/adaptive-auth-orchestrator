"""In-memory cadence baseline (local runs and unit tests); not shared across processes.

Same semantics as the Redis adapter: last N per customer and field, idempotent by event, an
idle TTL, and held samples that expire with their challenge. Writes use the caller's ``at``;
reads expire an idle baseline only when a ``clock`` is given.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from orchestrator.domain.app_signals import TypedField
from orchestrator.domain.behavior_baseline import BASELINE_IDLE_TTL, BASELINE_SIZE


@dataclass(frozen=True)
class _Held:
    event_id: UUID
    subject_id: str
    field: TypedField
    interval_mean_ms: int
    until: datetime


class InMemoryBehaviorBaselineStore:
    def __init__(
        self,
        size: int = BASELINE_SIZE,
        idle_ttl: timedelta = BASELINE_IDLE_TTL,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if size < 1 or idle_ttl <= timedelta(0):
            msg = "size and idle_ttl must be positive"
            raise ValueError(msg)
        self._size = size
        self._idle_ttl = idle_ttl
        #: (subject, field) -> (last write, {event_id: (at, mean)})
        self._sets: dict[tuple[str, TypedField], tuple[datetime, dict[UUID, tuple[datetime, int]]]]
        self._sets = {}
        self._held: dict[UUID, _Held] = {}
        self._clock = clock

    async def samples(self, subject_id: str, field: TypedField) -> tuple[int, ...]:
        entry = self._sets.get((subject_id, field))
        if entry is None:
            return ()
        written, members = entry
        if self._clock is not None and self._clock() - written > self._idle_ttl:
            del self._sets[(subject_id, field)]
            return ()
        return tuple(mean for _, mean in sorted(members.values()))

    async def add(
        self,
        subject_id: str,
        field: TypedField,
        event_id: UUID,
        interval_mean_ms: int,
        at: datetime,
    ) -> None:
        key = (subject_id, field)
        current = self._sets.get(key)
        members = {} if current is None or at - current[0] > self._idle_ttl else current[1]
        members.setdefault(event_id, (at, interval_mean_ms))
        newest = sorted(members.items(), key=lambda item: item[1])[-self._size :]
        self._sets[key] = (at, dict(newest))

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
        held = _Held(event_id or hold_id, subject_id, field, interval_mean_ms, until)
        self._held[hold_id] = held

    async def release(self, hold_id: UUID, at: datetime) -> bool:
        held = self._held.pop(hold_id, None)
        if held is None or at > held.until:
            return False
        await self.add(held.subject_id, held.field, held.event_id, held.interval_mean_ms, at)
        return True

    async def erase(self, subject_id: str) -> None:
        for key in [k for k in self._sets if k[0] == subject_id]:
            del self._sets[key]
        for hold_id in [k for k, h in self._held.items() if h.subject_id == subject_id]:
            del self._held[hold_id]
