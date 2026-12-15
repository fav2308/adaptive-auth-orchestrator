from fastapi.testclient import TestClient

from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.bootstrap import app_runtime, build_decision_service
from orchestrator.config import Settings, get_settings
from orchestrator.infra.db import async_url
from orchestrator.main import create_app


async def test_memory_runtime_by_default() -> None:
    async with app_runtime(Settings()) as runtime:
        assert isinstance(runtime.decisions.journal, InMemoryDecisionJournal)
        assert isinstance(runtime.decisions.idempotency, InMemoryIdempotencyStore)


async def test_postgres_and_redis_runtime_wiring_is_lazy() -> None:
    settings = Settings(
        storage_backend="postgres",
        idempotency_backend="redis",
        database_url="postgresql://u:p@localhost:1/db",
        redis_url="redis://localhost:1/0",
    )
    async with app_runtime(settings) as runtime:
        assert isinstance(runtime.decisions.journal, PostgresDecisionJournal)
        assert isinstance(runtime.decisions.idempotency, RedisIdempotencyStore)
        assert isinstance(runtime.inspection.audit, PostgresAuditLog)
        assert isinstance(runtime.inspection.costs, PostgresCostLedger)


def test_app_lifespan_builds_service_from_settings() -> None:
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        assert client.app.state.decision_service is not None  # type: ignore[attr-defined]


def test_async_url() -> None:
    assert async_url("postgresql://u@h/db") == "postgresql+asyncpg://u@h/db"
    assert async_url("postgres://u@h/db") == "postgresql+asyncpg://u@h/db"
    assert async_url("postgresql+asyncpg://u@h/db") == "postgresql+asyncpg://u@h/db"


def test_build_decision_service_accepts_custom_journal() -> None:
    from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger

    journal = InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger())
    service = build_decision_service(Settings(), journal=journal)
    assert service.journal is journal
    assert isinstance(build_decision_service(Settings()).journal, InMemoryDecisionJournal)


def test_inspect_page_disabled_by_default() -> None:
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/inspect").status_code == 404
        assert client.get("/inspect/api/decisions").status_code == 404
