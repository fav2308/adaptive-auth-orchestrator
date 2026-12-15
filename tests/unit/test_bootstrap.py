from fastapi.testclient import TestClient

from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.postgres_store import PostgresDecisionJournal
from orchestrator.bootstrap import decision_runtime
from orchestrator.config import Settings, get_settings
from orchestrator.infra.db import async_url
from orchestrator.main import create_app


async def test_memory_runtime_by_default() -> None:
    async with decision_runtime(Settings()) as service:
        assert isinstance(service.journal, InMemoryDecisionJournal)
        assert isinstance(service.idempotency, InMemoryIdempotencyStore)


async def test_postgres_and_redis_runtime_wiring_is_lazy() -> None:
    settings = Settings(
        storage_backend="postgres",
        idempotency_backend="redis",
        database_url="postgresql://u:p@localhost:1/db",
        redis_url="redis://localhost:1/0",
    )
    async with decision_runtime(settings) as service:
        assert isinstance(service.journal, PostgresDecisionJournal)
        assert isinstance(service.idempotency, RedisIdempotencyStore)


def test_app_lifespan_builds_service_from_settings() -> None:
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        assert client.app.state.decision_service is not None  # type: ignore[attr-defined]


def test_async_url() -> None:
    assert async_url("postgresql://u@h/db") == "postgresql+asyncpg://u@h/db"
    assert async_url("postgres://u@h/db") == "postgresql+asyncpg://u@h/db"
    assert async_url("postgresql+asyncpg://u@h/db") == "postgresql+asyncpg://u@h/db"
