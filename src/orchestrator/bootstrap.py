"""Composition root: wires ports to adapters from settings (simulators in Phase 1)."""

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.price_catalog_static import synthetic_price_catalog
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimulatorConfig,
)
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.config import Settings


def build_decision_service(settings: Settings) -> DecisionService:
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
        audit=InMemoryAuditLog(),
        costs=InMemoryCostLedger(),
        idempotency=InMemoryIdempotencyStore(),
    )
