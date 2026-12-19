"""Customer identity (ADR-0051): seal a CPF, index it blindly, and find a customer's cases.

- Sealed with AES-256-GCM under the active encryption key; the consumer and subject are
  the associated data, so a sealed CPF cannot be moved to another customer's row.
- Indexed with HMAC-SHA256 under a separate key: searchable by equality, not reversible.
- Keys come from the server's environment. Outside ``environment=local`` they are required;
  locally, fixed SYNTHETIC keys are used so demos and tests run without setup.
"""

import base64
import hashlib
import hmac
import os
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from orchestrator.application.clock import Clock, utc_now
from orchestrator.domain.cpf import mask_cpf, parse_cpf
from orchestrator.domain.identity import IdentityLink
from orchestrator.ports.identity_vault import IdentityVault

_KEY_BYTES = 32
_NONCE_BYTES = 12
#: Key id of the local SYNTHETIC keys: rows sealed with it are never production data.
LOCAL_KEY_ID = "local-synthetic"


class PiiKeysError(ValueError):
    """The CPF keys are missing or malformed: the process does not start."""


def _decode(value: str, what: str) -> bytes:
    try:
        key = base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise PiiKeysError(f"{what} is not base64") from exc
    if len(key) != _KEY_BYTES:
        raise PiiKeysError(f"{what} must be {_KEY_BYTES} bytes")
    return key


def new_key() -> str:
    """A fresh random key, base64 (for `python -m orchestrator.cli pii-key`)."""
    return base64.b64encode(os.urandom(_KEY_BYTES)).decode()


@dataclass(frozen=True)
class PiiKeys:
    #: Encryption keys by id; ``active`` seals, every one of them can open.
    encryption: Mapping[str, bytes]
    active: str
    #: The blind-index key (separate from encryption; rotating it means re-indexing).
    index: bytes

    @classmethod
    def parse(cls, encryption_keys: str, index_key: str) -> "PiiKeys":
        """``encryption_keys`` is ``id:base64,id:base64...`` (the first one is active)."""
        keys: dict[str, bytes] = {}
        for item in (part.strip() for part in encryption_keys.split(",")):
            key_id, sep, value = item.partition(":")
            if not sep or not key_id or key_id in keys:
                raise PiiKeysError("AAO_PII_ENCRYPTION_KEYS must be id:base64[,id:base64...]")
            keys[key_id] = _decode(value, f"encryption key {key_id!r}")
        index = _decode(index_key.strip(), "AAO_PII_INDEX_KEY")
        if index in keys.values():
            raise PiiKeysError("the index key must differ from every encryption key")
        return cls(encryption=keys, active=next(iter(keys)), index=index)

    @classmethod
    def local(cls) -> "PiiKeys":
        """Fixed SYNTHETIC keys for ``environment=local`` (public: never for real data)."""

        def derive(label: bytes) -> bytes:
            return hashlib.sha256(b"aao-local-synthetic-not-secret:" + label).digest()

        return cls(
            encryption={LOCAL_KEY_ID: derive(b"encryption")},
            active=LOCAL_KEY_ID,
            index=derive(b"index"),
        )

    @classmethod
    def from_settings(
        cls, environment: str, encryption_keys: str | None, index_key: str | None
    ) -> "PiiKeys":
        if encryption_keys and index_key:
            return cls.parse(encryption_keys, index_key)
        if encryption_keys or index_key:
            raise PiiKeysError("set both AAO_PII_ENCRYPTION_KEYS and AAO_PII_INDEX_KEY")
        if environment == "local":
            return cls.local()
        raise PiiKeysError(
            "AAO_PII_ENCRYPTION_KEYS and AAO_PII_INDEX_KEY are required outside "
            "environment=local (ADR-0051)"
        )


def _associated_data(consumer_id: str, subject_id: str) -> bytes:
    return f"{consumer_id}\x1f{subject_id}".encode()


class CpfProtector:
    def __init__(self, keys: PiiKeys) -> None:
        self._keys = keys

    def index(self, digits: str) -> str:
        return hmac.new(self._keys.index, digits.encode(), hashlib.sha256).hexdigest()

    def seal(self, digits: str, consumer_id: str, subject_id: str) -> tuple[str, bytes]:
        nonce = os.urandom(_NONCE_BYTES)
        key = self._keys.encryption[self._keys.active]
        sealed = AESGCM(key).encrypt(
            nonce, digits.encode(), _associated_data(consumer_id, subject_id)
        )
        return self._keys.active, nonce + sealed

    def open(self, link: IdentityLink) -> str:
        """The CPF digits of a link; ``KeyError`` if its key is no longer configured."""
        key = self._keys.encryption[link.key_id]
        nonce, sealed = link.cpf_sealed[:_NONCE_BYTES], link.cpf_sealed[_NONCE_BYTES:]
        aad = _associated_data(link.consumer_id, link.subject_id)
        return AESGCM(key).decrypt(nonce, sealed, aad).decode()


@dataclass(frozen=True)
class CustomerRef:
    consumer_id: str
    subject_id: str


class IdentityService:
    def __init__(
        self, vault: IdentityVault, protector: CpfProtector, clock: Clock = utc_now
    ) -> None:
        self._vault = vault
        self._protector = protector
        self._clock = clock

    async def link(self, event_id: UUID, consumer_id: str, subject_id: str, cpf: str) -> bool:
        """Store the CPF sent with a decision; a retry with the same CPF is a no-op.

        Raises ``InvalidCpfError`` (bad CPF) or ``IdentityConflictError`` (another CPF).
        """
        digits = parse_cpf(cpf)
        key_id, sealed = self._protector.seal(digits, consumer_id, subject_id)
        return await self._vault.record(
            IdentityLink(
                event_id=event_id,
                consumer_id=consumer_id,
                subject_id=subject_id,
                cpf_index=self._protector.index(digits),
                key_id=key_id,
                cpf_sealed=sealed,
                recorded_at=self._clock(),
            )
        )

    def index_of(self, cpf: str) -> str:
        """The blind index of a CPF (what an audit entry may record instead of the CPF)."""
        return self._protector.index(parse_cpf(cpf))

    async def customers(self, cpf: str, limit: int = 50) -> tuple[CustomerRef, ...]:
        """The consumers' subjects linked to a CPF, newest link first, without repeats."""
        links = await self._vault.by_index(self._protector.index(parse_cpf(cpf)), limit)
        seen: dict[tuple[str, str], CustomerRef] = {}
        for link in links:
            seen.setdefault(
                (link.consumer_id, link.subject_id), CustomerRef(link.consumer_id, link.subject_id)
            )
        return tuple(seen.values())

    async def masked_cpf(self, consumer_id: str, subject_id: str) -> str | None:
        """The subject's CPF as shown to people (***.456.789-**), if one was sent."""
        link = await self._vault.latest_for(consumer_id, subject_id)
        return mask_cpf(self._protector.open(link)) if link is not None else None
