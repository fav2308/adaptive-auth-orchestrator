"""Redis cadence baseline (ADR-0052 §4): one sorted set per customer and field.

Key ``<prefix>:<subject_id>:<field>``; member ``<event_id>|<interval_mean_ms>`` (the same
event is added once); score: epoch seconds of the write. Each add keeps the newest N members
and sets the key to expire after the idle TTL, so an inactive customer's baseline disappears.

A step-up's sample waits under ``<prefix>:held:<event_id>`` until its challenge passes, and
expires with the challenge. Only the means of these keys are behavioral biometrics; nothing
else is stored.
"""

import json
from datetime import datetime, timedelta
from uuid import UUID

from redis.asyncio import Redis

from orchestrator.domain.app_signals import TypedField
from orchestrator.domain.behavior_baseline import (
    BASELINE_IDLE_TTL,
    BASELINE_SIZE,
    BASELINE_VERSION,
)

DEFAULT_PREFIX = f"aao:baseline:{BASELINE_VERSION}"


class RedisBehaviorBaselineStore:
    def __init__(
        self,
        client: Redis,
        prefix: str = DEFAULT_PREFIX,
        size: int = BASELINE_SIZE,
        idle_ttl: timedelta = BASELINE_IDLE_TTL,
    ) -> None:
        if size < 1 or idle_ttl <= timedelta(0):
            msg = "size and idle_ttl must be positive"
            raise ValueError(msg)
        self._client = client
        self._prefix = prefix
        self._size = size
        self._idle_ttl = idle_ttl

    def _key(self, subject_id: str, field: TypedField) -> str:
        return f"{self._prefix}:{subject_id}:{field.value}"

    def _held_key(self, event_id: UUID) -> str:
        return f"{self._prefix}:held:{event_id}"

    async def samples(self, subject_id: str, field: TypedField) -> tuple[int, ...]:
        members = await self._client.zrange(self._key(subject_id, field), 0, -1)
        return tuple(_mean(m) for m in members)

    async def add(
        self,
        subject_id: str,
        field: TypedField,
        event_id: UUID,
        interval_mean_ms: int,
        at: datetime,
    ) -> None:
        key = self._key(subject_id, field)
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.zadd(key, {f"{event_id}|{interval_mean_ms}": at.timestamp()}, nx=True)
            pipe.zremrangebyrank(key, 0, -(self._size + 1))
            pipe.expire(key, int(self._idle_ttl.total_seconds()))
            await pipe.execute()

    async def hold(
        self,
        event_id: UUID,
        subject_id: str,
        field: TypedField,
        interval_mean_ms: int,
        until: datetime,
    ) -> None:
        value = json.dumps({"s": subject_id, "f": field.value, "m": interval_mean_ms})
        await self._client.set(self._held_key(event_id), value, pxat=_ms(until))

    async def release(self, event_id: UUID, at: datetime) -> bool:
        raw = await self._client.getdel(self._held_key(event_id))
        if raw is None:
            return False
        held = json.loads(raw)
        await self.add(held["s"], TypedField(held["f"]), event_id, int(held["m"]), at)
        return True

    async def erase(self, subject_id: str) -> None:
        await self._client.delete(*(self._key(subject_id, f) for f in TypedField))


def _ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def _mean(member: object) -> int:
    text = member.decode() if isinstance(member, bytes) else str(member)
    return int(text.rsplit("|", 1)[1])
