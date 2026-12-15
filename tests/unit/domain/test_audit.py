from uuid import UUID

from orchestrator.domain.audit import GENESIS_HASH, AuditEntry, entry_hash, verify_chain
from tests.factories import EVENT_ID, FIXED_NOW


def _chain(n: int) -> list[AuditEntry]:
    entries: list[AuditEntry] = []
    previous = GENESIS_HASH
    for i in range(1, n + 1):
        fields = {
            "sequence": i,
            "audit_id": UUID(int=i),
            "type": "decision",
            "event_id": EVENT_ID,
            "payload": {"score": i, "nested": {"b": 1, "a": [1, 2]}},
            "hash_prev": previous,
        }
        digest = entry_hash(**fields, timestamp=FIXED_NOW)  # type: ignore[arg-type]
        entries.append(AuditEntry(**fields, timestamp=FIXED_NOW, hash=digest))
        previous = digest
    return entries


def test_valid_chain_verifies() -> None:
    assert verify_chain(_chain(3))
    assert verify_chain([])


def test_tampered_payload_breaks_chain() -> None:
    chain = _chain(3)
    chain[1] = chain[1].model_copy(update={"payload": {"score": 999}})
    assert not verify_chain(chain)


def test_deleted_entry_breaks_chain() -> None:
    chain = _chain(3)
    del chain[1]
    assert not verify_chain(chain)


def test_relinked_chain_with_wrong_prev_breaks() -> None:
    chain = _chain(2)
    chain[1] = chain[1].model_copy(update={"hash_prev": "f" * 64})
    assert not verify_chain(chain)


def test_hash_is_independent_of_payload_key_order() -> None:
    common = {
        "sequence": 1,
        "audit_id": UUID(int=1),
        "type": "t",
        "event_id": EVENT_ID,
        "timestamp": FIXED_NOW,
        "hash_prev": GENESIS_HASH,
    }
    assert entry_hash(payload={"a": 1, "b": 2}, **common) == entry_hash(  # type: ignore[arg-type]
        payload={"b": 2, "a": 1},
        **common,  # type: ignore[arg-type]
    )


def test_hash_normalizes_timezone() -> None:
    from datetime import timedelta, timezone

    brt = FIXED_NOW.astimezone(timezone(timedelta(hours=-3)))
    common = {
        "sequence": 1,
        "audit_id": UUID(int=1),
        "type": "t",
        "event_id": EVENT_ID,
        "payload": {},
        "hash_prev": GENESIS_HASH,
    }
    assert entry_hash(timestamp=brt, **common) == entry_hash(timestamp=FIXED_NOW, **common)  # type: ignore[arg-type]
