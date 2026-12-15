"""In-memory API key store, and the SYNTHETIC demo keys as records (hashes only)."""

from collections.abc import Iterable
from datetime import UTC, datetime

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS
from orchestrator.domain.api_key import ApiKey, hash_key, key_id_of

_DEMO_CREATED_AT = datetime(2026, 12, 1, tzinfo=UTC)


def demo_api_key_records(approved_by: str = "repository") -> list[ApiKey]:
    records = []
    for consumer_id, plaintext in DEMO_API_KEYS.items():
        key_id = key_id_of(plaintext)
        if key_id is None:  # pragma: no cover - guarded by tests
            msg = f"malformed demo key for {consumer_id}"
            raise ValueError(msg)
        records.append(
            ApiKey(
                key_id=key_id,
                consumer_id=consumer_id,
                key_hash=hash_key(plaintext),
                created_at=_DEMO_CREATED_AT,
                approved_by=approved_by,
            )
        )
    return records


class InMemoryApiKeyStore:
    def __init__(self, keys: Iterable[ApiKey] = ()) -> None:
        self._keys: dict[str, ApiKey] = {}
        for key in keys:
            if key.key_id in self._keys:
                msg = f"duplicate key_id {key.key_id!r}"
                raise ValueError(msg)
            self._keys[key.key_id] = key

    async def find(self, key_id: str) -> ApiKey | None:
        return self._keys.get(key_id)

    @property
    def keys(self) -> tuple[ApiKey, ...]:
        return tuple(self._keys.values())


def demo_api_key_store() -> InMemoryApiKeyStore:
    return InMemoryApiKeyStore(demo_api_key_records())
