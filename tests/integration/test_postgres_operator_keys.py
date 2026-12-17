"""Operator keys against real Postgres (migration 0016, ADR-0038)."""

import argparse

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.operator_keys_postgres import (
    PostgresOperatorKeyRepository,
    PostgresOperatorKeyStore,
)
from orchestrator.application.auth import OperatorAuthenticator
from orchestrator.cli_operators import run_operators
from orchestrator.domain.api_key import AuthenticationError
from orchestrator.domain.operator import OperatorRole, new_operator_key
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration


async def test_create_authenticate_revoke(engine: AsyncEngine) -> None:
    repo = PostgresOperatorKeyRepository(engine)
    plaintext, record = new_operator_key("ana", OperatorRole.ANALYST, "po", FIXED_NOW)
    assert await repo.add(record)
    assert not await repo.add(record)  # same key again: no-op
    clash = new_operator_key("bia", OperatorRole.FINOPS, "po", FIXED_NOW, key_id=record.key_id)
    with pytest.raises(ValueError, match="already exists"):
        await repo.add(clash[1])

    store = PostgresOperatorKeyStore(repo)
    assert await store.refresh() == 1
    auth = OperatorAuthenticator(store, clock=lambda: FIXED_NOW)
    operator = await auth.operator_for(f"Bearer {plaintext}")
    assert (operator.operator_id, operator.role) == ("ana", OperatorRole.ANALYST)

    assert await repo.revoke(record.key_id, "po", FIXED_NOW)
    assert not await repo.revoke(record.key_id, "po", FIXED_NOW)
    with pytest.raises(ValueError, match="unknown"):
        await repo.revoke("nope0000", "po", FIXED_NOW)
    await store.refresh()
    with pytest.raises(AuthenticationError):
        await auth.operator_for(f"Bearer {plaintext}")


async def test_only_the_hash_is_stored_and_role_is_checked(engine: AsyncEngine) -> None:
    plaintext, record = new_operator_key("ana", OperatorRole.FINOPS, "po", FIXED_NOW)
    await PostgresOperatorKeyRepository(engine).add(record)
    async with engine.connect() as conn:
        dump = str((await conn.execute(text("SELECT * FROM operator_key"))).all())
    assert plaintext.split("_")[-1] not in dump
    assert record.key_hash in dump
    with pytest.raises(DBAPIError, match="ck_operator_key_role"):
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO operator_key VALUES ('abcdefgh', 'x', 'admin', :h, now(), 'po')"),
                {"h": "0" * 64},
            )


@pytest.mark.parametrize("table", ["operator_key", "operator_key_revocation"])
@pytest.mark.parametrize(
    "statement", ["UPDATE {t} SET key_id = 'x'", "DELETE FROM {t}", "TRUNCATE {t} CASCADE"]
)
async def test_database_enforces_append_only(
    engine: AsyncEngine, table: str, statement: str
) -> None:
    repo = PostgresOperatorKeyRepository(engine)
    _, record = new_operator_key("ana", OperatorRole.ANALYST, "po", FIXED_NOW)
    await repo.add(record)
    await repo.revoke(record.key_id, "po", FIXED_NOW)
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement.format(t=table)))


def _args(command: str, **kwargs: str) -> argparse.Namespace:
    return argparse.Namespace(command=command, **kwargs)


async def test_cli_create_list_revoke_and_seed_demo(engine: AsyncEngine, database_url: str) -> None:
    assert await run_operators(_args("list"), database_url, "local") == "no operator keys"
    created = await run_operators(
        _args("create", operator="ana", role="analyst", approved_by="po"), database_url, "local"
    )
    header, plaintext, warning = created.splitlines()
    key_id = header.split()[0].removeprefix("key_id=")
    assert "role=analyst" in header
    assert "cannot be shown again" in warning

    listing = await run_operators(_args("list"), database_url, "local")
    assert key_id in listing
    assert "analyst" in listing
    assert plaintext not in listing

    revoke = _args("revoke", key_id=key_id, approved_by="po")
    assert "revoked" in await run_operators(revoke, database_url, "local")
    assert "already revoked" in await run_operators(revoke, database_url, "local")

    seed = _args("seed-demo", approved_by="po")
    assert (await run_operators(seed, database_url, "local")).count("loaded") == 2
    assert (await run_operators(seed, database_url, "local")).count("already loaded") == 2
    with pytest.raises(ValueError, match="AAO_ENVIRONMENT=local"):
        await run_operators(seed, database_url, "production")
