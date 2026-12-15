"""Redis idempotency store. Each operation is one atomic Lua script."""

import json
from datetime import timedelta
from typing import Any, cast

from pydantic import JsonValue
from redis.asyncio import Redis

from orchestrator.domain.idempotency import IdempotencyConflictError, IdempotencyErrorCode

_RESERVE = """
if redis.call('EXISTS', KEYS[1]) == 0 then
    redis.call('HSET', KEYS[1], 'fp', ARGV[1], 'state', 'in_progress')
    redis.call('PEXPIRE', KEYS[1], ARGV[2])
    return {'new', '', ''}
end
return {redis.call('HGET', KEYS[1], 'state'), redis.call('HGET', KEYS[1], 'fp'),
        redis.call('HGET', KEYS[1], 'response') or ''}
"""

_COMPLETE = """
if redis.call('EXISTS', KEYS[1]) == 0 then return 0 end
redis.call('HSET', KEYS[1], 'state', 'done', 'response', ARGV[1])
return 1
"""

_RELEASE = """
if redis.call('HGET', KEYS[1], 'state') == 'in_progress' then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


def _text(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


class RedisIdempotencyStore:
    def __init__(
        self,
        client: Redis,
        ttl: timedelta = timedelta(hours=24),
        prefix: str = "aao:idem",
    ) -> None:
        if ttl <= timedelta(0):
            msg = "ttl must be positive"
            raise ValueError(msg)
        self._client = client
        self._ttl_ms = int(ttl.total_seconds() * 1000)
        self._prefix = prefix

    def _key(self, scope: str, key: str) -> str:
        return f"{self._prefix}:{scope}:{key}"

    async def _eval(self, script: str, key: str, *args: str | int) -> Any:
        return await cast(Any, self._client).eval(script, 1, key, *args)

    async def reserve(self, scope: str, key: str, fingerprint: str) -> dict[str, JsonValue] | None:
        state, stored_fp, response = (
            _text(v)
            for v in await self._eval(_RESERVE, self._key(scope, key), fingerprint, self._ttl_ms)
        )
        if state == "new":
            return None
        if stored_fp != fingerprint:
            raise IdempotencyConflictError(
                IdempotencyErrorCode.KEY_REUSED_WITH_DIFFERENT_REQUEST,
                "idempotency key was already used with a different request",
            )
        if state != "done":
            raise IdempotencyConflictError(
                IdempotencyErrorCode.REQUEST_IN_PROGRESS,
                "a request with this idempotency key is still being processed",
            )
        stored: dict[str, JsonValue] = json.loads(response)
        return stored

    async def complete(self, scope: str, key: str, response: dict[str, JsonValue]) -> None:
        payload = json.dumps(response, separators=(",", ":"))
        if not await self._eval(_COMPLETE, self._key(scope, key), payload):
            msg = "complete() called without a reservation"
            raise LookupError(msg)

    async def release(self, scope: str, key: str) -> None:
        await self._eval(_RELEASE, self._key(scope, key))
