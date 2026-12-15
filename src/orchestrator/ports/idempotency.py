"""Port: idempotency key store."""

from typing import Protocol

from pydantic import JsonValue


class IdempotencyStore(Protocol):
    async def reserve(self, scope: str, key: str, fingerprint: str) -> dict[str, JsonValue] | None:
        """Reserve ``(scope, key)`` for a new request.

        Return ``None`` if the caller should process the request, or the stored response if
        the same request was already completed. Raise ``IdempotencyConflictError`` if the key
        was used with another fingerprint or is still being processed.
        """
        ...

    async def complete(self, scope: str, key: str, response: dict[str, JsonValue]) -> None:
        """Store the response of a reserved request."""
        ...

    async def release(self, scope: str, key: str) -> None:
        """Drop an unfinished reservation, so a failed request can be retried."""
        ...
