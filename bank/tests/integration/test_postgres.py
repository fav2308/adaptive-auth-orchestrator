"""Postgres: migrations, the seed command, append-only facts and the service's own store.

Needs ``BANK_TEST_DATABASE_URL`` (a database whose name ends in ``_test``). The API flows
run on Postgres too: the ``bank`` fixture is parametrized over both stores.
"""

import asyncio
import os
from collections.abc import Iterator

import asyncpg
import pytest
from fastapi.testclient import TestClient

from bank_sim.infra.migrate import migrate, plain_url
from bank_sim.infra.seed import seed
from bank_sim.main import create_app
from tests.conftest import settings_for_tests
from tests.integration.reset import reset

URL = os.environ.get("BANK_TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(URL is None, reason="BANK_TEST_DATABASE_URL not set"),
]


@pytest.fixture
def url() -> Iterator[str]:
    assert URL is not None
    asyncio.run(reset(URL))
    yield URL


async def _fetch(url: str, sql: str) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(plain_url(url))
    try:
        return list(await conn.fetch(sql))
    finally:
        await conn.close()


async def _execute(url: str, sql: str) -> None:
    conn = await asyncpg.connect(plain_url(url))
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


def test_migrations_apply_once_and_seed_is_idempotent(url: str) -> None:
    assert asyncio.run(migrate(url)) == ["0001_bank.sql"]
    assert asyncio.run(migrate(url)) == []
    settings = settings_for_tests(database_url=url)
    assert asyncio.run(seed(settings)) == 5
    assert asyncio.run(seed(settings)) == 0
    rows = asyncio.run(_fetch(url, "SELECT handle, password_hash FROM bank_customer ORDER BY 1"))
    assert [r["handle"] for r in rows] == ["ana", "joao", "lucia", "marina", "pedro"]
    assert all(r["password_hash"].startswith("$argon2id$") for r in rows)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE bank_ledger_entry SET amount_brl = 0",
        "DELETE FROM bank_ledger_entry",
        "TRUNCATE bank_ledger_entry",
        "INSERT INTO bank_login_record (record_id, customer_no, occurred_at, result) "
        "VALUES (gen_random_uuid(), 1, now(), 'ok'); UPDATE bank_login_record SET region = 'x'",
        "TRUNCATE bank_event_log",
    ],
)
def test_facts_are_append_only(url: str, sql: str) -> None:
    asyncio.run(migrate(url))
    asyncio.run(seed(settings_for_tests(database_url=url)))
    with pytest.raises(asyncpg.RaiseError, match="append-only"):
        asyncio.run(_execute(url, sql))


def test_the_seed_command_needs_a_database() -> None:
    with pytest.raises(SystemExit):
        asyncio.run(seed(settings_for_tests(database_url=None)))


def test_the_service_opens_its_postgres_store(url: str) -> None:
    asyncio.run(migrate(url))
    asyncio.run(seed(settings_for_tests(database_url=url)))
    with TestClient(create_app(settings_for_tests(database_url=url))) as client:
        assert len(client.get("/v1/customers").json()) == 5
        assert client.get("/v1/onboarding/identities").json()[0]["has_account"] is False
