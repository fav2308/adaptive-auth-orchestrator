"""Redis cadence baseline (ADR-0052 §4), layout ``cadence-v2``.

Per customer and field, under ``<prefix>:<subject_id>:<field>``:

- a sorted set of event ids, scored by the epoch seconds of the write (``ZADD NX``: one event
  is one sample, whatever its mean);
- a hash ``...:means`` from event id to ``interval_mean_ms``.

Each add keeps the newest N events (dropping the rest from both) and sets both keys to expire
after the idle TTL, so an inactive customer's baseline disappears.

A step-up's sample waits under ``<prefix>:held:<hold_id>`` (the challenge id) until that
challenge passes, and expires with it; ``release`` takes it with ``GETDEL``, so it is added at
most once. The customer's index ``<prefix>:held-index:<subject_id>`` lists their held samples,
so ``erase`` deletes those too (LGPD). Only the means are behavioral biometrics; nothing else
is stored.
"""

import json
from datetime import datetime, timedelta
from uuid import UUID

from redis.asyncio import Redis

from orchestrator.domain.app_signals import TypedField
from orchestrator.domain.behavior_baseline import BASELINE_IDLE_TTL, BASELINE_SIZE

#: Key layout version (v2: one event is one sample, held samples indexed per customer).
LAYOUT = "cadence-v2"
DEFAULT_PREFIX = f"aao:baseline:{LAYOUT}"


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

    def _held_key(self, hold_id: UUID | str) -> str:
        return f"{self._prefix}:held:{hold_id}"

    def _index_key(self, subject_id: str) -> str:
        return f"{self._prefix}:held-index:{subject_id}"

    async def samples(self, subject_id: str, field: TypedField) -> tuple[int, ...]:
        key = self._key(subject_id, field)
        events = [_text(e) for e in await self._client.zrange(key, 0, -1)]
        if not events:
            return ()
        means = await self._client.hmget(f"{key}:means", events)
        return tuple(int(m) for m in means if m is not None)

    async def add(
        self,
        subject_id: str,
        field: TypedField,
        event_id: UUID,
        interval_mean_ms: int,
        at: datetime,
    ) -> None:
        key = self._key(subject_id, field)
        means = f"{key}:means"
        ttl = int(self._idle_ttl.total_seconds())
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.zadd(key, {str(event_id): at.timestamp()}, nx=True)
            pipe.hsetnx(means, str(event_id), interval_mean_ms)
            pipe.expire(key, ttl)
            pipe.expire(means, ttl)
            await pipe.execute()
        dropped = await self._client.zrange(key, 0, -(self._size + 1))
        if dropped:
            async with self._client.pipeline(transaction=True) as pipe:
                pipe.zrem(key, *dropped)
                pipe.hdel(means, *dropped)
                await pipe.execute()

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
        value = json.dumps(
            {
                "e": str(event_id or hold_id),
                "s": subject_id,
                "f": field.value,
                "m": interval_mean_ms,
                "u": until.timestamp(),
            }
        )
        index = self._index_key(subject_id)
        expires = _ms(until)
        current = await self._client.pexpiretime(index)
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.set(self._held_key(hold_id), value, pxat=expires)
            pipe.sadd(index, str(hold_id))
            if current < expires:  # -1 (no expiry) or -2 (new key) included
                pipe.pexpireat(index, expires)
            await pipe.execute()

    async def release(self, hold_id: UUID, at: datetime) -> bool:
        raw = await self._client.getdel(self._held_key(hold_id))
        if raw is None:
            return False
        held = json.loads(raw)
        await self._client.srem(self._index_key(held["s"]), str(hold_id))
        if at.timestamp() > float(held["u"]):
            return False
        field = TypedField(held["f"])
        await self.add(held["s"], field, UUID(held["e"]), int(held["m"]), at)
        return True

    async def erase(self, subject_id: str) -> None:
        index = self._index_key(subject_id)
        held = await self._client.smembers(index)
        keys = [self._key(subject_id, f) for f in TypedField]
        await self._client.delete(
            *keys,
            *(f"{k}:means" for k in keys),
            *(self._held_key(_text(h)) for h in held),
            index,
        )


def _ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def _text(value: object) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)
