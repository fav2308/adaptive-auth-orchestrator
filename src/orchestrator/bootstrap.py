"""Composition root: wires ports to adapters from settings."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

from redis.asyncio import Redis

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.demo_profiles import (
    DEMO_DEVICES,
    DEMO_FAILING_DEVICES,
    DEMO_FAILING_SUBJECTS,
    DEMO_SUBJECTS,
)
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.adapters.price_catalog_static import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimulatorConfig,
)
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.application.inspection import InspectionService
from orchestrator.config import Settings
from orchestrator.infra.db import create_engine
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.idempotency import IdempotencyStore


@dataclass(frozen=True)
class Runtime:
    """Everything the API needs, built once per process."""

    decisions: DecisionService
    inspection: InspectionService


def _enricher(settings: Settings) -> Enricher:
    return Enricher(
        device=DeviceFingerprintSimulator(
            config=SimulatorConfig(
                latency_ms=settings.sim_device_latency_ms,
                failure_rate=settings.sim_failure_rate,
                seed=settings.sim_seed,
            ),
            overrides=DEMO_DEVICES,
            failing_keys=DEMO_FAILING_DEVICES,
        ),
        bureau=BureauSimulator(
            config=SimulatorConfig(
                latency_ms=settings.sim_bureau_latency_ms,
                failure_rate=settings.sim_failure_rate,
                seed=settings.sim_seed,
            ),
            overrides=DEMO_SUBJECTS,
            failing_keys=DEMO_FAILING_SUBJECTS,
        ),
        prices=synthetic_price_catalog(),
        timeout_ms=settings.provider_timeout_ms,
    )


def build_runtime(
    settings: Settings,
    *,
    stores: tuple[AuditLog, CostLedger, DecisionJournal] | None = None,
    idempotency: IdempotencyStore | None = None,
) -> Runtime:
    """Build the runtime; storage defaults to in-memory adapters shared by all services."""
    if stores is None:
        audit, costs = InMemoryAuditLog(), InMemoryCostLedger()
        stores = (audit, costs, InMemoryDecisionJournal(audit, costs))
    audit_log, cost_ledger, journal = stores
    decisions = DecisionService(
        consumers=synthetic_registry(),
        enricher=_enricher(settings),
        prices=synthetic_price_catalog(),
        journal=journal,
        idempotency=idempotency or InMemoryIdempotencyStore(),
    )
    return Runtime(
        decisions=decisions, inspection=InspectionService(audit=audit_log, costs=cost_ledger)
    )


def build_decision_service(
    settings: Settings,
    *,
    journal: DecisionJournal | None = None,
    idempotency: IdempotencyStore | None = None,
) -> DecisionService:
    """Decision service only (tests and scripts). Prefer ``build_runtime`` for the app."""
    runtime = build_runtime(settings, idempotency=idempotency)
    if journal is None:
        return runtime.decisions
    return DecisionService(
        consumers=runtime.decisions.consumers,
        enricher=runtime.decisions.enricher,
        prices=runtime.decisions.prices,
        journal=journal,
        idempotency=runtime.decisions.idempotency,
    )


@asynccontextmanager
async def app_runtime(settings: Settings) -> AsyncIterator[Runtime]:
    """Open the configured backends for the app's lifetime and close them on shutdown."""
    async with AsyncExitStack() as stack:
        stores: tuple[AuditLog, CostLedger, DecisionJournal] | None = None
        idempotency: IdempotencyStore | None = None
        if settings.storage_backend == "postgres":
            engine = create_engine(settings.database_url)
            stack.push_async_callback(engine.dispose)
            stores = (
                PostgresAuditLog(engine),
                PostgresCostLedger(engine),
                PostgresDecisionJournal(engine),
            )
        if settings.idempotency_backend == "redis":
            client = Redis.from_url(settings.redis_url)
            stack.push_async_callback(client.aclose)
            idempotency = RedisIdempotencyStore(client)
        yield build_runtime(settings, stores=stores, idempotency=idempotency)
