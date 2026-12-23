"""Fixtures: the bank app over a fake orchestrator, on the memory store or Postgres."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from bank_sim.adapters.memory_store import MemoryStore
from bank_sim.adapters.orchestrator_http import HttpOrchestrator
from bank_sim.config import Settings
from bank_sim.main import create_app, memory_store
from bank_sim.ports.store import BankStore
from tests.fake_orchestrator import API_KEY, FakeOrchestrator

DATABASE_URL = os.environ.get("BANK_TEST_DATABASE_URL")


def settings_for_tests(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "demo": True,
        "argon2_time_cost": 1,
        "argon2_memory_kib": 64,
        "database_url": None,
    }
    values.update(overrides)
    return Settings(**values)


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def fake() -> FakeOrchestrator:
    return FakeOrchestrator()


async def _postgres_store(settings: Settings) -> BankStore:
    from bank_sim.adapters.postgres_store import PostgresStore
    from bank_sim.infra.migrate import migrate
    from tests.integration.reset import reset

    assert DATABASE_URL is not None
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from bank_sim.adapters.postgres_store import async_url

    await reset(DATABASE_URL)
    await migrate(DATABASE_URL)
    # No pool: the test client runs on another event loop than this setup.
    store = PostgresStore(create_async_engine(async_url(DATABASE_URL), poolclass=NullPool))
    from bank_sim.application.core import make_hasher
    from bank_sim.application.seed import seed_rows

    hasher = make_hasher(settings)
    for customer, opening in seed_rows(lambda p: str(hasher.hash(p))):
        await store.seed_customer(customer, opening)
    return store


STORES = ["memory"] + (["postgres"] if DATABASE_URL else [])


@pytest.fixture(params=STORES)
def store_kind(request: pytest.FixtureRequest) -> str:
    return str(request.param)


class Bank:
    """A TestClient on the bank with helpers; ``clock`` can be moved."""

    def __init__(self, client: TestClient, fake: FakeOrchestrator, clock: Clock, store: BankStore):
        self.client = client
        self.fake = fake
        self.clock = clock
        self.store = store

    def post(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        token: str | None = None,
        key: str | None = None,
    ) -> Any:
        headers = {"Idempotency-Key": key or str(uuid4())}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return self.client.post(path, json=body or {}, headers=headers)

    def get(self, path: str, *, token: str | None = None) -> Any:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return self.client.get(path, headers=headers)


def make_bank(
    fake: FakeOrchestrator, store_kind: str = "memory", **overrides: Any
) -> Iterator[Bank]:
    settings = settings_for_tests(**overrides)
    loop_store: BankStore
    if store_kind == "postgres":
        loop_store = asyncio.run(_postgres_store(settings))
    else:
        loop_store = asyncio.run(memory_store(settings))
    clock = Clock()
    app = create_app(
        settings, store=loop_store, orchestrator=HttpOrchestrator(fake.client(), API_KEY)
    )
    with TestClient(app) as client:
        app.state.ctx.clock = clock
        yield Bank(client, fake, clock, loop_store)


@pytest.fixture
def bank(fake: FakeOrchestrator, store_kind: str) -> Iterator[Bank]:
    yield from make_bank(fake, store_kind)


@pytest.fixture
async def memory() -> AsyncIterator[MemoryStore]:
    yield await memory_store(settings_for_tests())
