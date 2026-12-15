"""API keys against real Postgres (migration 0005)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.api_keys_postgres import PostgresApiKeyRepository, PostgresApiKeyStore
from orchestrator.application.auth import Authenticator
from orchestrator.domain.api_key import AuthenticationError, new_key
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration


async def test_create_authenticate_revoke(engine: AsyncEngine) -> None:
    repo = PostgresApiKeyRepository(engine)
    plaintext, record = new_key("cards-app", "po", FIXED_NOW)
    assert await repo.add(record)
    assert not await repo.add(record)  # same key again: no-op
    with pytest.raises(ValueError, match="already exists"):
        await repo.add(new_key("pix-app", "po", FIXED_NOW, key_id=record.key_id)[1])

    store = PostgresApiKeyStore(repo)
    assert await store.refresh() == 1
    auth = Authenticator(store, clock=lambda: FIXED_NOW)
    assert await auth.consumer_for(f"Bearer {plaintext}") == "cards-app"

    assert await repo.revoke(record.key_id, "po", FIXED_NOW)
    assert not await repo.revoke(record.key_id, "po", FIXED_NOW)
    with pytest.raises(ValueError, match="unknown"):
        await repo.revoke("nope0000", "po", FIXED_NOW)
    await store.refresh()
    with pytest.raises(AuthenticationError):
        await auth.consumer_for(f"Bearer {plaintext}")


async def test_only_the_hash_is_stored(engine: AsyncEngine) -> None:
    plaintext, record = new_key("cards-app", "po", FIXED_NOW)
    await PostgresApiKeyRepository(engine).add(record)
    async with engine.connect() as conn:
        dump = str((await conn.execute(text("SELECT * FROM api_key"))).all())
    assert plaintext.split("_")[-1] not in dump
    assert record.key_hash in dump


@pytest.mark.parametrize("table", ["api_key", "api_key_revocation"])
@pytest.mark.parametrize("statement", ["UPDATE {t} SET key_id = 'x'", "DELETE FROM {t}"])
async def test_database_enforces_append_only(
    engine: AsyncEngine, table: str, statement: str
) -> None:
    repo = PostgresApiKeyRepository(engine)
    _, record = new_key("cards-app", "po", FIXED_NOW)
    await repo.add(record)
    await repo.revoke(record.key_id, "po", FIXED_NOW)
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement.format(t=table)))
