"""Per-consumer API keys (FR-1, ADR-0003): the credential decides who the caller is.

Format: ``aao_<key_id>_<secret>``. ``key_id`` is public (lookup, logs, revocation); the
secret is 48 random hex characters. Only ``sha256(key)`` is stored: the key is shown once at
creation. A plain hash is enough because the secret is random and long (no dictionary to
attack); comparison is constant-time.
"""

import hashlib
import hmac
import re
import secrets
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field

from orchestrator.domain.errors import DomainError
from orchestrator.domain.primitives import FROZEN, Identifier

_KEY_RE = re.compile(r"^aao_([a-z0-9]{8,16})_([A-Za-z0-9-]{32,128})$")


class AuthenticationError(DomainError):
    """Missing, malformed, unknown or revoked key. One code for all, so nothing leaks."""

    code = "UNAUTHENTICATED"


class ApiKey(BaseModel):
    model_config = FROZEN

    key_id: str = Field(pattern=r"^[a-z0-9]{8,16}$")
    consumer_id: Identifier
    key_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: AwareDatetime
    approved_by: Identifier
    revoked_at: AwareDatetime | None = None

    def is_active(self, now: datetime) -> bool:
        return self.revoked_at is None or now < self.revoked_at


def hash_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


def key_id_of(plaintext: str) -> str | None:
    """The public id of a well-formed key, or ``None``."""
    match = _KEY_RE.match(plaintext)
    return match.group(1) if match else None


def new_key(
    consumer_id: str, approved_by: str, now: datetime, *, key_id: str | None = None
) -> tuple[str, ApiKey]:
    """Generate a key. Returns ``(plaintext, record)``; store the record, show the plaintext."""
    kid = key_id or secrets.token_hex(5)
    plaintext = f"aao_{kid}_{secrets.token_hex(24)}"
    record = ApiKey(
        key_id=kid,
        consumer_id=consumer_id,
        key_hash=hash_key(plaintext),
        created_at=now,
        approved_by=approved_by,
    )
    return plaintext, record


def authenticate(plaintext: str, record: ApiKey | None, now: datetime) -> str:
    """Return the consumer of a valid key or raise :class:`AuthenticationError`."""
    valid = (
        record is not None
        and hmac.compare_digest(record.key_hash, hash_key(plaintext))
        and record.is_active(now)
    )
    if not valid or record is None:
        raise AuthenticationError("invalid or missing API key")
    return record.consumer_id
