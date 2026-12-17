"""In-memory operator key store, and the SYNTHETIC demo operator keys (hashes only)."""

from collections.abc import Iterable
from datetime import UTC, datetime

from orchestrator.adapters.demo_profiles import DEMO_OPERATOR_KEYS
from orchestrator.domain.api_key import hash_key
from orchestrator.domain.operator import OperatorKey, OperatorRole, operator_key_id_of

_DEMO_CREATED_AT = datetime(2026, 12, 17, tzinfo=UTC)


def demo_operator_key_records(approved_by: str = "repository") -> list[OperatorKey]:
    records = []
    for operator_id, (role, plaintext) in DEMO_OPERATOR_KEYS.items():
        key_id = operator_key_id_of(plaintext)
        if key_id is None:  # pragma: no cover - guarded by tests
            msg = f"malformed demo operator key for {operator_id}"
            raise ValueError(msg)
        records.append(
            OperatorKey(
                key_id=key_id,
                operator_id=operator_id,
                role=OperatorRole(role),
                key_hash=hash_key(plaintext),
                created_at=_DEMO_CREATED_AT,
                approved_by=approved_by,
            )
        )
    return records


class InMemoryOperatorKeyStore:
    def __init__(self, keys: Iterable[OperatorKey] = ()) -> None:
        self._keys: dict[str, OperatorKey] = {}
        for key in keys:
            if key.key_id in self._keys:
                msg = f"duplicate key_id {key.key_id!r}"
                raise ValueError(msg)
            self._keys[key.key_id] = key

    async def find(self, key_id: str) -> OperatorKey | None:
        return self._keys.get(key_id)

    @property
    def keys(self) -> tuple[OperatorKey, ...]:
        return tuple(self._keys.values())


def demo_operator_key_store() -> InMemoryOperatorKeyStore:
    return InMemoryOperatorKeyStore(demo_operator_key_records())
