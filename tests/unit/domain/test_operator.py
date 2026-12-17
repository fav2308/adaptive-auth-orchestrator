from datetime import timedelta

import pytest

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS, DEMO_OPERATOR_KEYS
from orchestrator.adapters.operator_keys_memory import (
    InMemoryOperatorKeyStore,
    demo_operator_key_records,
    demo_operator_key_store,
)
from orchestrator.application.auth import OperatorAuthenticator
from orchestrator.domain.api_key import AuthenticationError, hash_key, key_id_of
from orchestrator.domain.operator import (
    ForbiddenError,
    Operator,
    OperatorRole,
    authenticate_operator,
    authorize,
    new_operator_key,
    operator_key_id_of,
)
from tests.factories import FIXED_NOW

ANALYST = OperatorRole.ANALYST
FINOPS = OperatorRole.FINOPS


def test_new_key_is_random_well_formed_and_stored_as_hash() -> None:
    plaintext, record = new_operator_key("ana", ANALYST, "po", FIXED_NOW)
    other, _ = new_operator_key("ana", ANALYST, "po", FIXED_NOW)
    assert plaintext != other
    assert plaintext.startswith("aaop_")
    assert operator_key_id_of(plaintext) == record.key_id
    assert record.key_hash == hash_key(plaintext)
    assert plaintext not in record.model_dump_json()
    assert authenticate_operator(plaintext, record, FIXED_NOW) == Operator(
        operator_id="ana", role=ANALYST
    )


def test_consumer_and_operator_keys_never_cross() -> None:
    """A consumer key is not an operator key, and the reverse (separate formats)."""
    plaintext, _ = new_operator_key("ana", ANALYST, "po", FIXED_NOW)
    assert key_id_of(plaintext) is None
    for consumer_key in DEMO_API_KEYS.values():
        assert operator_key_id_of(consumer_key) is None


@pytest.mark.parametrize(
    "value",
    ["", "aaop_x_y", "aaop_UPPER123_" + "a" * 32, "aao_abcdefgh_" + "a" * 32, "aaop_abcdefgh_s"],
)
def test_malformed_keys_have_no_id(value: str) -> None:
    assert operator_key_id_of(value) is None


def test_wrong_secret_unknown_and_revoked_keys_fail_the_same_way() -> None:
    plaintext, record = new_operator_key("ana", ANALYST, "po", FIXED_NOW)
    revoked = record.model_copy(update={"revoked_at": FIXED_NOW})
    for key, rec in ((plaintext + "x", record), (plaintext, None), (plaintext, revoked)):
        with pytest.raises(AuthenticationError, match="invalid or missing operator key"):
            authenticate_operator(key, rec, FIXED_NOW)
    # A revocation in the future is not effective yet.
    later = record.model_copy(update={"revoked_at": FIXED_NOW + timedelta(hours=1)})
    assert authenticate_operator(plaintext, later, FIXED_NOW).role is ANALYST


def test_authorize_checks_the_role() -> None:
    analyst = Operator(operator_id="ana", role=ANALYST)
    assert authorize(analyst, frozenset({ANALYST, FINOPS})) is analyst
    with pytest.raises(ForbiddenError, match="'analyst' may not") as error:
        authorize(analyst, frozenset({FINOPS}))
    assert error.value.code == "FORBIDDEN"


def test_demo_keys_are_synthetic_one_per_role_and_hash_only() -> None:
    records = demo_operator_key_records()
    assert {r.role for r in records} == {ANALYST, FINOPS}
    for operator_id, (role, plaintext) in DEMO_OPERATOR_KEYS.items():
        assert "synthetic-not-secret" in plaintext
        record = next(r for r in records if r.operator_id == operator_id)
        assert record.role == role
        assert plaintext not in record.model_dump_json()


def test_memory_store_rejects_duplicate_key_ids() -> None:
    _, record = new_operator_key("ana", ANALYST, "po", FIXED_NOW)
    with pytest.raises(ValueError, match="duplicate"):
        InMemoryOperatorKeyStore([record, record])


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "Bearer",
        "Basic abc",
        "Bearer aao_abcdefgh_" + "a" * 32,
        "Bearer aaop_nope0000_" + "a" * 32,
    ],
)
async def test_authenticator_rejects_missing_malformed_and_unknown(header: str | None) -> None:
    auth = OperatorAuthenticator(demo_operator_key_store(), clock=lambda: FIXED_NOW)
    with pytest.raises(AuthenticationError):
        await auth.operator_for(header)


async def test_authenticator_returns_the_operator_of_each_demo_key() -> None:
    auth = OperatorAuthenticator(demo_operator_key_store(), clock=lambda: FIXED_NOW)
    for operator_id, (role, plaintext) in DEMO_OPERATOR_KEYS.items():
        operator = await auth.operator_for(f"bearer {plaintext}")
        assert operator == Operator(operator_id=operator_id, role=OperatorRole(role))
