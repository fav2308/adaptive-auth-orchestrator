"""Redis rolling Pix volume (ADR-0028): one sorted set per subject, shared by every process.

Key ``<prefix>:<subject_id>``; member ``<event_id>|<value>`` (the same event is counted once);
score: epoch seconds of the decision. Each add drops entries older than ``retention`` and sets
the key to expire after it, so idle subjects cost nothing. Values are read back as Decimal.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from redis.asyncio import Redis

DEFAULT_PREFIX = "aao:pix-volume"
#: Longest window a policy may ask for (``NewAccountPixLimit.window_hours`` <= 168).
DEFAULT_RETENTION = timedelta(hours=168)


class RedisPixVolumeStore:
    def __init__(
        self, client: Redis, prefix: str = DEFAULT_PREFIX, retention: timedelta = DEFAULT_RETENTION
    ) -> None:
        if retention <= timedelta(0):
            msg = "retention must be positive"
            raise ValueError(msg)
        self._client = client
        self._prefix = prefix
        self._retention = retention

    def _key(self, subject_id: str) -> str:
        return f"{self._prefix}:{subject_id}"

    async def total(self, subject_id: str, since: datetime, until: datetime) -> Decimal:
        members = await self._client.zrangebyscore(
            self._key(subject_id), f"({since.timestamp()}", until.timestamp()
        )
        return sum((_value(m) for m in members), Decimal(0))

    async def count(self, subject_id: str, since: datetime, until: datetime) -> int:
        return int(
            await self._client.zcount(
                self._key(subject_id), f"({since.timestamp()}", until.timestamp()
            )
        )

    async def add(self, subject_id: str, event_id: UUID, value_brl: Decimal, at: datetime) -> None:
        key = self._key(subject_id)
        oldest = (at - self._retention).timestamp()
        async with self._client.pipeline(transaction=True) as pipe:
            pipe.zadd(key, {f"{event_id}|{value_brl}": at.timestamp()}, nx=True)
            pipe.zremrangebyscore(key, "-inf", oldest)
            pipe.expire(key, int(self._retention.total_seconds()))
            await pipe.execute()


def _value(member: object) -> Decimal:
    text = member.decode() if isinstance(member, bytes) else str(member)
    return Decimal(text.rsplit("|", 1)[1])
