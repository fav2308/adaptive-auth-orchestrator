"""In-memory idempotency store with TTL (Redis adapter comes in a later step)."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import JsonValue

from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.idempotency import IdempotencyConflictError, IdempotencyErrorCode


@dataclass
class _Record:
    fingerprint: str
    expires_at: datetime
    response: dict[str, JsonValue] | None = None


class InMemoryIdempotencyStore:
    def __init__(self, ttl: timedelta = timedelta(hours=24), clock: Clock = utc_now) -> None:
        if ttl <= timedelta(0):
            msg = "ttl must be positive"
            raise ValueError(msg)
        self._ttl = ttl
        self._clock = clock
        self._records: dict[tuple[str, str], _Record] = {}
        self._lock = asyncio.Lock()

    async def reserve(self, scope: str, key: str, fingerprint: str) -> dict[str, JsonValue] | None:
        async with self._lock:
            now = self._clock()
            record = self._records.get((scope, key))
            if record is not None and record.expires_at <= now:
                record = None
            if record is None:
                self._records[(scope, key)] = _Record(fingerprint, now + self._ttl)
                return None
            if record.fingerprint != fingerprint:
                raise IdempotencyConflictError(
                    IdempotencyErrorCode.KEY_REUSED_WITH_DIFFERENT_REQUEST,
                    "idempotency key was already used with a different request",
                )
            if record.response is None:
                raise IdempotencyConflictError(
                    IdempotencyErrorCode.REQUEST_IN_PROGRESS,
                    "a request with this idempotency key is still being processed",
                )
            return record.response

    async def complete(self, scope: str, key: str, response: dict[str, JsonValue]) -> None:
        async with self._lock:
            record = self._records.get((scope, key))
            if record is None:
                msg = "complete() called without a reservation"
                raise LookupError(msg)
            record.response = response

    async def release(self, scope: str, key: str) -> None:
        async with self._lock:
            record = self._records.get((scope, key))
            if record is not None and record.response is None:
                del self._records[(scope, key)]
