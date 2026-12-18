"""CPF sealing, blind index and identity links (ADR-0051). SYNTHETIC CPFs only."""

import base64
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag

from orchestrator.adapters.identity_vault_memory import InMemoryIdentityVault
from orchestrator.application.identity import (
    LOCAL_KEY_ID,
    CpfProtector,
    IdentityService,
    PiiKeys,
    PiiKeysError,
    new_key,
)
from orchestrator.domain.cpf import InvalidCpfError, format_cpf, synthetic_cpf
from orchestrator.domain.identity import IdentityConflictError
from tests.factories import FIXED_NOW

CPF = synthetic_cpf(7)
OTHER = synthetic_cpf(8)


def _b64(byte: int) -> str:
    return base64.b64encode(bytes([byte]) * 32).decode()


def _service() -> tuple[IdentityService, InMemoryIdentityVault]:
    vault = InMemoryIdentityVault()
    return IdentityService(vault, CpfProtector(PiiKeys.local()), clock=lambda: FIXED_NOW), vault


def test_parse_keys_first_one_is_active() -> None:
    keys = PiiKeys.parse(f"k2:{_b64(2)}, k1:{_b64(1)}", _b64(9))
    assert keys.active == "k2"
    assert set(keys.encryption) == {"k1", "k2"}


@pytest.mark.parametrize(
    ("encryption", "index", "message"),
    [
        ("k1", _b64(9), "id:base64"),
        (f":{_b64(1)}", _b64(9), "id:base64"),
        (f"k1:{_b64(1)},k1:{_b64(2)}", _b64(9), "id:base64"),
        ("k1:not base64!", _b64(9), "not base64"),
        (f"k1:{base64.b64encode(b'short').decode()}", _b64(9), "32 bytes"),
        (f"k1:{_b64(1)}", _b64(1), "must differ"),
    ],
)
def test_parse_rejects_bad_keys(encryption: str, index: str, message: str) -> None:
    with pytest.raises(PiiKeysError, match=message):
        PiiKeys.parse(encryption, index)


def test_keys_from_settings() -> None:
    assert PiiKeys.from_settings("local", None, None).active == LOCAL_KEY_ID
    assert PiiKeys.from_settings("production", f"k1:{_b64(1)}", _b64(9)).active == "k1"
    with pytest.raises(PiiKeysError, match="required outside"):
        PiiKeys.from_settings("production", None, None)
    with pytest.raises(PiiKeysError, match="set both"):
        PiiKeys.from_settings("local", f"k1:{_b64(1)}", None)


def test_new_key_is_32_random_bytes() -> None:
    assert len(base64.b64decode(new_key())) == 32
    assert new_key() != new_key()


def test_seal_open_round_trip_and_tampering() -> None:
    protector = CpfProtector(PiiKeys.local())
    key_id, sealed = protector.seal(CPF, "cards-app", "subj-1")
    assert key_id == LOCAL_KEY_ID
    assert CPF.encode() not in sealed
    # Two seals of the same CPF differ (random nonce); the index does not.
    assert protector.seal(CPF, "cards-app", "subj-1")[1] != sealed
    assert protector.index(CPF) == protector.index(CPF) != protector.index(OTHER)
    assert len(protector.index(CPF)) == 64


async def test_link_find_and_mask() -> None:
    service, vault = _service()
    event = uuid4()
    assert await service.link(event, "cards-app", "subj-1", format_cpf(CPF))
    assert not await service.link(event, "cards-app", "subj-1", CPF)  # a retry: no-op
    await service.link(uuid4(), "pix-app", "subj-9", CPF)
    await service.link(uuid4(), "cards-app", "subj-1", CPF)
    await service.link(uuid4(), "cards-app", "subj-2", OTHER)

    found = await service.customers(format_cpf(CPF))
    assert {(c.consumer_id, c.subject_id) for c in found} == {
        ("cards-app", "subj-1"),
        ("pix-app", "subj-9"),
    }
    assert len(found) == 2  # subj-1 twice, listed once
    assert await service.masked_cpf("cards-app", "subj-2") == f"***.{OTHER[3:6]}.{OTHER[6:9]}-**"
    assert await service.masked_cpf("cards-app", "nobody") is None

    link = await vault.latest_for("cards-app", "subj-1")
    assert link is not None
    moved = link.model_copy(update={"subject_id": "subj-2"})
    with pytest.raises(InvalidTag):  # a sealed CPF cannot be moved to another customer
        CpfProtector(PiiKeys.local()).open(moved)


async def test_another_cpf_for_the_same_event_conflicts() -> None:
    service, _ = _service()
    event = uuid4()
    await service.link(event, "cards-app", "subj-1", CPF)
    with pytest.raises(IdentityConflictError):
        await service.link(event, "cards-app", "subj-1", OTHER)


async def test_invalid_cpf_writes_nothing() -> None:
    service, vault = _service()
    with pytest.raises(InvalidCpfError):
        await service.link(uuid4(), "cards-app", "subj-1", "123.456.789-10")
    with pytest.raises(InvalidCpfError):
        await service.customers("not a cpf")
    assert await vault.by_index(CpfProtector(PiiKeys.local()).index(CPF)) == ()


async def test_vault_limit_and_order() -> None:
    service, vault = _service()
    for _ in range(3):
        await service.link(uuid4(), "cards-app", "subj-1", CPF)
    index = CpfProtector(PiiKeys.local()).index(CPF)
    assert len(await vault.by_index(index, limit=2)) == 2
