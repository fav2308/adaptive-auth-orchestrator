from datetime import timedelta

import pytest

from orchestrator.adapters.api_keys_memory import (
    InMemoryApiKeyStore,
    demo_api_key_records,
    demo_api_key_store,
)
from orchestrator.adapters.demo_profiles import DEMO_API_KEYS
from orchestrator.application.auth import Authenticator
from orchestrator.domain.api_key import (
    AuthenticationError,
    authenticate,
    hash_key,
    key_id_of,
    new_key,
)
from tests.factories import FIXED_NOW


def test_new_key_is_random_well_formed_and_stored_as_hash() -> None:
    plaintext, record = new_key("cards-app", "po", FIXED_NOW)
    other, _ = new_key("cards-app", "po", FIXED_NOW)
    assert plaintext != other
    assert key_id_of(plaintext) == record.key_id
    assert record.key_hash == hash_key(plaintext)
    assert plaintext not in record.model_dump_json()
    assert authenticate(plaintext, record, FIXED_NOW) == "cards-app"


@pytest.mark.parametrize(
    "value",
    ["", "aao_x_y", "aao_UPPER123_" + "a" * 32, "xyz_abcdefgh_" + "a" * 32, "aao_abcdefgh_short"],
)
def test_malformed_keys_have_no_id(value: str) -> None:
    assert key_id_of(value) is None


def test_wrong_secret_unknown_and_revoked_keys_fail_the_same_way() -> None:
    plaintext, record = new_key("cards-app", "po", FIXED_NOW)
    wrong = plaintext[:-1] + ("0" if plaintext[-1] != "0" else "1")
    revoked = record.model_copy(update={"revoked_at": FIXED_NOW})
    for key, rec in ((wrong, record), (plaintext, None), (plaintext, revoked)):
        with pytest.raises(AuthenticationError) as exc:
            authenticate(key, rec, FIXED_NOW)
        assert exc.value.code == "UNAUTHENTICATED"
    # a revocation only counts from its instant on
    assert authenticate(plaintext, revoked, FIXED_NOW - timedelta(seconds=1)) == "cards-app"


def test_demo_keys_are_well_formed_and_map_to_their_consumers() -> None:
    records = {r.consumer_id: r for r in demo_api_key_records()}
    assert set(records) == set(DEMO_API_KEYS)
    for consumer, plaintext in DEMO_API_KEYS.items():
        assert authenticate(plaintext, records[consumer], FIXED_NOW) == consumer


def test_memory_store_rejects_duplicate_ids() -> None:
    record = demo_api_key_records()[0]
    with pytest.raises(ValueError, match="duplicate"):
        InMemoryApiKeyStore([record, record])


@pytest.mark.parametrize(
    "header",
    [None, "", "Bearer", "Token aao_democards_x", "Bearer garbage"],
)
async def test_authenticator_rejects_bad_headers(header: str | None) -> None:
    with pytest.raises(AuthenticationError):
        await Authenticator(demo_api_key_store()).consumer_for(header)


async def test_authenticator_accepts_bearer_case_insensitively() -> None:
    header = f"bearer {DEMO_API_KEYS['pix-app']}"
    assert await Authenticator(demo_api_key_store()).consumer_for(header) == "pix-app"
