"""Redis feature store (ADR-0015): one JSON value per subject or device, with a TTL.

Keys are ``<prefix>:<feature set version>:subject:<id>`` and ``…:device:<id>``, so a new
version never reads values of another. Each load overwrites the keys it holds; a subject that
left the lookback keeps its last value until the TTL expires it, after which it is unknown.
A value that does not parse is treated as unknown (logged), never as "no risk".
"""

import logging
from datetime import timedelta
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from redis.asyncio import Redis

from orchestrator.domain.features import (
    FEATURE_SET_VERSION,
    DeviceFeatures,
    FeatureSnapshot,
    SubjectFeatures,
)

logger = logging.getLogger("orchestrator.features")

DEFAULT_PREFIX = "aao:features"
_BATCH = 1000
M = TypeVar("M", bound=BaseModel)


class RedisFeatureStore:
    def __init__(
        self,
        client: Redis,
        ttl: timedelta = timedelta(hours=72),
        prefix: str = DEFAULT_PREFIX,
        version: str = FEATURE_SET_VERSION,
    ) -> None:
        if ttl <= timedelta(0):
            msg = "ttl must be positive"
            raise ValueError(msg)
        self._client = client
        self._ttl = int(ttl.total_seconds())
        self._prefix = f"{prefix}:{version}"
        self._version = version

    def _key(self, kind: str, key: str) -> str:
        return f"{self._prefix}:{kind}:{key}"

    async def _get(self, kind: str, key: str, model: type[M]) -> M | None:
        raw = await self._client.get(self._key(kind, key))
        if raw is None:
            return None
        try:
            return model.model_validate_json(raw)
        except ValidationError:
            logger.warning("unreadable %s features for %s; treated as unknown", kind, key)
            return None

    async def subject(self, subject_id: str) -> SubjectFeatures | None:
        return await self._get("subject", subject_id, SubjectFeatures)

    async def device(self, device_id: str) -> DeviceFeatures | None:
        return await self._get("device", device_id, DeviceFeatures)

    async def load(self, snapshot: FeatureSnapshot) -> int:
        if snapshot.feature_set_version != self._version:
            msg = f"snapshot is {snapshot.feature_set_version}, this store serves {self._version}"
            raise ValueError(msg)
        items: list[tuple[str, str]] = [
            (self._key("subject", s.subject_id), s.model_dump_json()) for s in snapshot.subjects
        ]
        items += [(self._key("device", d.device_id), d.model_dump_json()) for d in snapshot.devices]
        for start in range(0, len(items), _BATCH):
            async with self._client.pipeline(transaction=False) as pipe:
                for key, value in items[start : start + _BATCH]:
                    pipe.set(key, value, ex=self._ttl)
                await pipe.execute()
        return len(items)
