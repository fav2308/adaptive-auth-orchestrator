"""Integration fixtures. Point them at disposable services:

    AAO_TEST_DATABASE_URL=postgresql://orchestrator:orchestrator@localhost:5432/orchestrator_test
    AAO_TEST_REDIS_URL=redis://localhost:6379/15

Tests are skipped when the variables are unset. The database is migrated up and back down.
"""

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.infra.db import create_engine
from orchestrator.infra.migrate import downgrade, upgrade


@pytest.fixture
def database_url() -> str:
    url = os.environ.get("AAO_TEST_DATABASE_URL")
    if not url:
        pytest.skip("AAO_TEST_DATABASE_URL not set")
    return url


@pytest.fixture
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    await asyncio.to_thread(downgrade, database_url)
    await asyncio.to_thread(upgrade, database_url)
    engine = create_engine(database_url)
    try:
        yield engine
    finally:
        await engine.dispose()
        await asyncio.to_thread(downgrade, database_url)


@pytest.fixture
async def redis_client() -> AsyncIterator[Redis]:
    url = os.environ.get("AAO_TEST_REDIS_URL")
    if not url:
        pytest.skip("AAO_TEST_REDIS_URL not set")
    client = Redis.from_url(url)
    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()
        await client.aclose()
