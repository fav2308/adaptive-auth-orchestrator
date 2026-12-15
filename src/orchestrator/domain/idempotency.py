"""Idempotency rules (FR-6, CLAUDE.md rule 6).

A key is scoped to the consumer, so two consumers can never collide. The same key with the
same request replays the stored response; the same key with a different request is a conflict.
"""

import hashlib
import json
from enum import StrEnum

from pydantic import JsonValue

from orchestrator.domain.errors import DomainError


class IdempotencyErrorCode(StrEnum):
    KEY_REUSED_WITH_DIFFERENT_REQUEST = "IDEMPOTENCY_KEY_REUSED"
    REQUEST_IN_PROGRESS = "IDEMPOTENCY_REQUEST_IN_PROGRESS"


class IdempotencyConflictError(DomainError):
    def __init__(self, code: IdempotencyErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


def request_fingerprint(request: dict[str, JsonValue]) -> str:
    """Stable hash of a request body, independent of key order."""
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()
