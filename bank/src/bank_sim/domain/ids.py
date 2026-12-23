"""Identifiers and tokens (ADR-0052 §1, §5). Pure.

- ``event_id`` = UUIDv5(bank namespace, Idempotency-Key): a retry at any hop replays.
- ``subject_id`` = ``bank-cust-<n>``.
- ``device_id`` = ``bank-dev-`` + 16 hex of HMAC-SHA256(bank key, install_id): the
  orchestrator never sees the install id.
- Session and flow tokens are 32 opaque bytes, stored only as their SHA-256. They are derived
  from a server secret and the request's idempotency scope and key, so a retried request
  gets the same token back without the bank ever keeping it in clear.
"""

import base64
import hashlib
import hmac
from uuid import UUID, uuid5

#: SYNTHETIC namespace of the bank's event ids (fixed: changing it would break replays).
BANK_EVENT_NAMESPACE = UUID("6f726c61-6261-6e6b-8000-000000005500")
SUBJECT_PREFIX = "bank-cust-"
DEVICE_PREFIX = "bank-dev-"


def event_id_for(idempotency_key: str) -> UUID:
    return uuid5(BANK_EVENT_NAMESPACE, idempotency_key)


def subject_id(customer_no: int) -> str:
    return f"{SUBJECT_PREFIX}{customer_no}"


def device_id_for(install_id: UUID, key: bytes) -> str:
    digest = hmac.new(key, str(install_id).encode(), hashlib.sha256).hexdigest()
    return f"{DEVICE_PREFIX}{digest[:16]}"


def sha256_hex(value: str | bytes) -> str:
    data = value.encode() if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def derive_token(secret: bytes, scope: str, key: str, purpose: str) -> str:
    """A 32-byte opaque token, base64url without padding (43 characters)."""
    digest = hmac.new(secret, f"{purpose}|{scope}|{key}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def request_fingerprint(secret: bytes, canonical: str) -> str:
    """HMAC of the canonical request: a short password inside cannot be brute-forced back."""
    return hmac.new(secret, canonical.encode(), hashlib.sha256).hexdigest()


def credential_hmac(key: bytes, login_digest: str) -> str:
    """What the bank stores for a device credential: an HMAC under the bank's device key of
    the hex digest the app sends at login. A leaked database alone does not log anyone in
    (QA 5.3 M1)."""
    return hmac.new(key, f"device-credential|{login_digest}".encode(), hashlib.sha256).hexdigest()


def same_digest(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
