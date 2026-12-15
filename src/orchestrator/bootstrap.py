"""Composition root: wires ports to adapters from settings."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from redis.asyncio import Redis

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.postgres_store import PostgresDecisionJournal
from orchestrator.adapters.price_catalog_static import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimulatorConfig,
)
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.config import Settings
from orchestrator.infra.db import create_engine
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.idempotency import IdempotencyStore


def build_decision_service(
    settings: Settings,
    *,
    journal: DecisionJournal | None = None,
    idempotency: IdempotencyStore | None = None,
) -> DecisionService:
    """Build the service; storage defaults to in-memory adapters."""
    prices = synthetic_price_catalog()
    enricher = Enricher(
        device=DeviceFingerprintSimulator(
            config=SimulatorConfig(
                latency_ms=settings.sim_device_latency_ms,
                failure_rate=settings.sim_failure_rate,
                seed=settings.sim_seed,
            )
        ),
        bureau=BureauSimulator(
            config=SimulatorConfig(
                latency_ms=settings.sim_bureau_latency_ms,
                failure_rate=settings.sim_failure_rate,
                seed=settings.sim_seed,
            )
        ),
        prices=prices,
        timeout_ms=settings.provider_timeout_ms,
    )
    return DecisionService(
        consumers=synthetic_registry(),
        enricher=enricher,
        prices=prices,
        journal=journal or InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger()),
        idempotency=idempotency or InMemoryIdempotencyStore(),
    )


@asynccontextmanager
async def decision_runtime(settings: Settings) -> AsyncIterator[DecisionService]:
    """Open the configured backends for the app's lifetime and close them on shutdown."""
    async with AsyncExitStack() as stack:
        journal: DecisionJournal | None = None
        idempotency: IdempotencyStore | None = None
        if settings.storage_backend == "postgres":
            engine = create_engine(settings.database_url)
            stack.push_async_callback(engine.dispose)
            journal = PostgresDecisionJournal(engine)
        if settings.idempotency_backend == "redis":
            client = Redis.from_url(settings.redis_url)
            stack.push_async_callback(client.aclose)
            idempotency = RedisIdempotencyStore(client)
        yield build_decision_service(settings, journal=journal, idempotency=idempotency)
