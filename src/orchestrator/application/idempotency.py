"""Run an operation at most once per idempotency key."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic import JsonValue

from orchestrator.domain.idempotency import request_fingerprint
from orchestrator.ports.idempotency import IdempotencyStore


@dataclass(frozen=True)
class IdempotentResult:
    response: dict[str, JsonValue]
    replayed: bool


async def run_idempotent(
    store: IdempotencyStore,
    *,
    scope: str,
    key: str,
    request: dict[str, JsonValue],
    operation: Callable[[], Awaitable[dict[str, JsonValue]]],
) -> IdempotentResult:
    """Replay a completed response, or run ``operation`` and store its result.

    If ``operation`` raises, the reservation is released so the client can retry.
    """
    fingerprint = request_fingerprint(request)
    stored = await store.reserve(scope, key, fingerprint)
    if stored is not None:
        return IdempotentResult(response=stored, replayed=True)
    try:
        response = await operation()
    except BaseException:
        await store.release(scope, key)
        raise
    await store.complete(scope, key, response)
    return IdempotentResult(response=response, replayed=False)
