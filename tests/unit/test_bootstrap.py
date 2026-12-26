import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.api_keys_postgres import PostgresApiKeyStore
from orchestrator.adapters.consumer_registry_postgres import PostgresConsumerRegistry
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.feature_store_memory import InMemoryFeatureStore
from orchestrator.adapters.feature_store_redis import RedisFeatureStore
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.operator_keys_postgres import PostgresOperatorKeyStore
from orchestrator.adapters.policy_registry_postgres import PostgresPolicyRegistry
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.adapters.price_catalog_postgres import PostgresPriceCatalog
from orchestrator.adapters.review_store_postgres import PostgresReviewStore
from orchestrator.bootstrap import app_runtime, build_decision_service, build_runtime
from orchestrator.config import Settings, get_settings
from orchestrator.infra.db import async_url
from orchestrator.main import create_app


async def test_memory_runtime_by_default() -> None:
    async with app_runtime(Settings()) as runtime:
        assert isinstance(runtime.decisions.journal, InMemoryDecisionJournal)
        assert isinstance(runtime.decisions.idempotency, InMemoryIdempotencyStore)
        assert runtime.decisions.feature_store is None


async def test_shadow_scoring_reads_features_from_redis() -> None:
    settings = Settings(
        shadow_scoring=True, feature_timeout_ms=7, redis_url="redis://localhost:1/0"
    )
    async with app_runtime(settings) as runtime:
        assert isinstance(runtime.decisions.feature_store, RedisFeatureStore)
        assert runtime.decisions.feature_timeout_ms == 7


def test_shadow_scoring_without_a_store_uses_an_empty_one() -> None:
    from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger

    journal = InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger())
    service = build_decision_service(Settings(shadow_scoring=True), journal=journal)
    assert isinstance(service.feature_store, InMemoryFeatureStore)


_PG_SETTINGS = Settings(
    storage_backend="postgres",
    idempotency_backend="redis",
    database_url="postgresql://u:p@localhost:1/db",
    redis_url="redis://localhost:1/0",
)


async def test_postgres_and_redis_runtime_wiring_is_lazy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _loaded(self: PostgresPriceCatalog) -> int:
        return 1

    monkeypatch.setattr(PostgresPriceCatalog, "refresh", _loaded)
    monkeypatch.setattr(PostgresConsumerRegistry, "refresh", _loaded)
    monkeypatch.setattr(PostgresApiKeyStore, "refresh", _loaded)
    monkeypatch.setattr(PostgresOperatorKeyStore, "refresh", _loaded)
    monkeypatch.setattr(PostgresPolicyRegistry, "refresh", _loaded)
    async with app_runtime(_PG_SETTINGS) as runtime:
        assert isinstance(runtime.decisions.journal, PostgresDecisionJournal)
        assert isinstance(runtime.decisions.idempotency, RedisIdempotencyStore)
        assert isinstance(runtime.inspection.audit, PostgresAuditLog)
        assert isinstance(runtime.inspection.costs, PostgresCostLedger)
        assert isinstance(runtime.decisions.prices, PostgresPriceCatalog)
        assert runtime.challenges.prices is runtime.decisions.prices
        assert isinstance(runtime.decisions.consumers, PostgresConsumerRegistry)
        assert isinstance(runtime.authenticator.keys, PostgresApiKeyStore)
        assert isinstance(runtime.operators.keys, PostgresOperatorKeyStore)
        assert isinstance(runtime.decisions.policies, PostgresPolicyRegistry)
        assert isinstance(runtime.finops.agents, PostgresAgentStore)
        assert runtime.review_desk is not None
        assert isinstance(runtime.review_desk.reviews.reviews, PostgresReviewStore)


@pytest.mark.parametrize("empty", ["prices catalog", "consumers registry"])
async def test_postgres_runtime_refuses_to_start_with_an_empty_catalog(
    monkeypatch: pytest.MonkeyPatch, empty: str
) -> None:
    async def _count(self: object) -> int:
        return 0 if (isinstance(self, PostgresPriceCatalog)) == (empty == "prices catalog") else 1

    monkeypatch.setattr(PostgresPriceCatalog, "refresh", _count)
    monkeypatch.setattr(PostgresConsumerRegistry, "refresh", _count)
    monkeypatch.setattr(PostgresApiKeyStore, "refresh", _count)
    with pytest.raises(RuntimeError, match=f"{empty} is empty"):
        async with app_runtime(_PG_SETTINGS):
            pass  # pragma: no cover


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


async def test_empty_key_stores_do_not_block_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _count(self: object) -> int:
        return 0 if isinstance(self, PostgresApiKeyStore | PostgresOperatorKeyStore) else 1

    for cls in (
        PostgresPriceCatalog,
        PostgresConsumerRegistry,
        PostgresApiKeyStore,
        PostgresOperatorKeyStore,
        PostgresPolicyRegistry,
    ):
        monkeypatch.setattr(cls, "refresh", _count)
    async with app_runtime(_PG_SETTINGS) as runtime:
        assert isinstance(runtime.authenticator.keys, PostgresApiKeyStore)
        assert isinstance(runtime.operators.keys, PostgresOperatorKeyStore)


async def test_postgres_runtime_refuses_to_start_without_an_active_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _count(self: object) -> int:
        return 0 if isinstance(self, PostgresPolicyRegistry) else 1

    for cls in (
        PostgresPriceCatalog,
        PostgresConsumerRegistry,
        PostgresApiKeyStore,
        PostgresOperatorKeyStore,
        PostgresPolicyRegistry,
    ):
        monkeypatch.setattr(cls, "refresh", _count)
    with pytest.raises(RuntimeError, match=r"no active version.*policies seed"):
        async with app_runtime(_PG_SETTINGS):
            pass  # pragma: no cover


def test_cpf_keys_are_required_outside_local() -> None:
    import base64

    import pytest
    from pydantic import SecretStr

    from orchestrator.application.identity import PiiKeysError

    with pytest.raises(PiiKeysError, match="required outside"):
        build_runtime(Settings(environment="production"))
    key = base64.b64encode(bytes(32)).decode()
    index = base64.b64encode(bytes([1]) * 32).decode()
    runtime = build_runtime(
        Settings(
            environment="production",
            pii_encryption_keys=SecretStr(f"k1:{key}"),
            pii_index_key=SecretStr(index),
        )
    )
    assert runtime.identity is not None


def test_inspect_page_refuses_to_start_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """QA 5.8 M1: /inspect has no authentication, so production refuses it at startup."""
    from orchestrator.config import InspectForbiddenError, check_inspect, get_settings
    from orchestrator.main import create_app

    for environment in ("production", " PRODUCTION "):
        with pytest.raises(InspectForbiddenError, match="production"):
            check_inspect(environment, enabled=True)
        check_inspect(environment, enabled=False)
    check_inspect("local", enabled=True)
    with pytest.raises(InspectForbiddenError):
        build_runtime(Settings(environment="production", inspect_enabled=True))

    monkeypatch.setenv("AAO_ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        with pytest.raises(InspectForbiddenError):
            create_app(inspect_enabled=True)
        monkeypatch.setenv("AAO_INSPECT_ENABLED", "true")
        get_settings.cache_clear()
        with pytest.raises(InspectForbiddenError):
            create_app()
        paths = {getattr(r, "path", "") for r in create_app(inspect_enabled=False).routes}
        assert not any(p.startswith("/inspect") for p in paths)
    finally:
        get_settings.cache_clear()
