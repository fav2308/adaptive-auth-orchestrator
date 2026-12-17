"""Composition root: wires ports to adapters from settings."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from redis.asyncio import Redis

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore
from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.api_keys_memory import demo_api_key_store
from orchestrator.adapters.api_keys_postgres import PostgresApiKeyRepository, PostgresApiKeyStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.consumer_registry_postgres import (
    PostgresConsumerRegistry,
    PostgresConsumerRepository,
)
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.demo_profiles import (
    DEMO_BIOMETRIC_CAPTURES,
    DEMO_DEVICES,
    DEMO_FAILING_DEVICES,
    DEMO_FAILING_SUBJECTS,
    DEMO_NO_FACE_SUBJECTS,
    DEMO_SIM_SWAPS,
    DEMO_SUBJECTS,
)
from orchestrator.adapters.factor_simulators import (
    BiometricsSimulator,
    OtpSimulator,
    TransactionalPasswordSimulator,
)
from orchestrator.adapters.feature_store_memory import InMemoryFeatureStore
from orchestrator.adapters.feature_store_redis import RedisFeatureStore
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.llm_anthropic import AnthropicLlm
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.pix_volume_memory import InMemoryPixVolumeStore
from orchestrator.adapters.pix_volume_redis import RedisPixVolumeStore
from orchestrator.adapters.policy_registry_memory import InMemoryPolicyRegistry
from orchestrator.adapters.policy_registry_postgres import (
    PostgresPolicyRegistry,
    PostgresPolicyRepository,
)
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresChallengeStore,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.price_catalog_postgres import (
    PostgresPriceCatalog,
    PostgresPriceRepository,
)
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimSwapSimulator,
    SimulatorConfig,
)
from orchestrator.agents.case_review import AGENT as CASE_REVIEWER
from orchestrator.agents.case_review import template_opinion
from orchestrator.agents.explainer import AGENT as EXPLAINER
from orchestrator.agents.explainer import ExplanationService, template_answer
from orchestrator.agents.policy_optimizer import AGENT as POLICY_OPTIMIZER
from orchestrator.agents.policy_optimizer import template_suggestion
from orchestrator.agents.runtime import AgentRunner
from orchestrator.application.auth import Authenticator
from orchestrator.application.challenge_service import LOCK_TTL, ChallengeService
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.application.inspection import InspectionService
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.application.showback import ShowbackService
from orchestrator.config import Settings
from orchestrator.domain.llm import LlmRequest
from orchestrator.infra.db import create_engine
from orchestrator.ports.agent_store import AgentStore
from orchestrator.ports.api_keys import ApiKeyStore
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.challenge_store import ChallengeStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.features import FeatureStore
from orchestrator.ports.idempotency import IdempotencyStore
from orchestrator.ports.llm import LlmClient, LlmUnavailableError
from orchestrator.ports.pix_volume import PixVolumeStore
from orchestrator.ports.policy_registry import PolicyRegistry
from orchestrator.ports.price_catalog import PriceCatalog


@dataclass(frozen=True)
class Runtime:
    """Everything the API needs, built once per process."""

    decisions: DecisionService
    challenges: ChallengeService
    inspection: InspectionService
    authenticator: Authenticator
    showback: ShowbackService
    #: ``None`` when ``llm_backend`` is ``off``: the explanation endpoint answers 503.
    explanations: ExplanationService | None = None


#: Storage handles: audit log, cost ledger, journal (atomic writer) and challenge reads.
Stores = tuple[AuditLog, CostLedger, DecisionJournal, ChallengeStore]


def _enricher(settings: Settings, prices: PriceCatalog) -> Enricher:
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
        prices=prices,
        timeout_ms=settings.provider_timeout_ms,
        sim=SimSwapSimulator(
            config=SimulatorConfig(
                latency_ms=settings.sim_simswap_latency_ms,
                failure_rate=settings.sim_failure_rate,
                seed=settings.sim_seed,
            ),
            overrides=DEMO_SIM_SWAPS,
        ),
        sim_timeout_ms=settings.sim_check_timeout_ms,
        face=_biometrics(settings),
    )


def _biometrics(settings: Settings) -> BiometricsSimulator:
    config = SimulatorConfig(failure_rate=settings.sim_failure_rate, seed=settings.sim_seed)
    return BiometricsSimulator(
        config=config, overrides=DEMO_BIOMETRIC_CAPTURES, not_enrolled=DEMO_NO_FACE_SUBJECTS
    )


def _challenge_service(
    settings: Settings,
    journal: DecisionJournal,
    store: ChallengeStore,
    idem: IdempotencyStore,
    locks: IdempotencyStore,
    prices: PriceCatalog,
    consumers: ConsumerRegistry,
    policies: PolicyRegistry,
) -> ChallengeService:
    config = SimulatorConfig(failure_rate=settings.sim_failure_rate, seed=settings.sim_seed)
    return ChallengeService(
        challenges=store,
        otp=OtpSimulator(config=config),
        biometrics=_biometrics(settings),
        password=TransactionalPasswordSimulator(config=config),
        prices=prices,
        consumers=consumers,
        journal=journal,
        idempotency=idem,
        locks=locks,
        timeout_ms=settings.factor_timeout_ms,
        suspensions=store,
        policies=policies,
    )


def challenge_lock_ttl(settings: Settings) -> timedelta:
    """Long enough for the slowest dispatch (two sends at the factor timeout, plus margin)."""
    return max(LOCK_TTL, timedelta(milliseconds=settings.factor_timeout_ms * 5))


def build_runtime(
    settings: Settings,
    *,
    stores: Stores | None = None,
    idempotency: IdempotencyStore | None = None,
    challenge_locks: IdempotencyStore | None = None,
    prices: PriceCatalog | None = None,
    consumers: ConsumerRegistry | None = None,
    api_keys: ApiKeyStore | None = None,
    policies: PolicyRegistry | None = None,
    features: FeatureStore | None = None,
    llm: LlmClient | None = None,
    agent_store: AgentStore | None = None,
    pix_volume: PixVolumeStore | None = None,
) -> Runtime:
    """Build the runtime; storage defaults to in-memory adapters shared by all services.

    With ``shadow_scoring`` on and no feature store given, an empty in-memory store is used:
    scorer v2 then sees every subject and device as having no history.
    """
    if stores is None:
        audit, costs, challenges = (
            InMemoryAuditLog(),
            InMemoryCostLedger(),
            InMemoryChallengeStore(),
        )
        stores = (audit, costs, InMemoryDecisionJournal(audit, costs, challenges), challenges)
    audit_log, cost_ledger, journal, challenge_store = stores
    idem = idempotency or InMemoryIdempotencyStore()
    prices = prices or synthetic_price_catalog()
    consumers = consumers or synthetic_registry()
    policies = policies or InMemoryPolicyRegistry()
    decisions = DecisionService(
        consumers=consumers,
        enricher=_enricher(settings, prices),
        prices=prices,
        journal=journal,
        idempotency=idem,
        policies=policies,
        suspensions=challenge_store,
        pix_volume=pix_volume or InMemoryPixVolumeStore(),
        pix_volume_timeout_ms=settings.pix_volume_timeout_ms,
        shadow_timeout_ms=settings.shadow_timeout_ms,
        feature_store=(features or InMemoryFeatureStore()) if settings.shadow_scoring else None,
        feature_timeout_ms=settings.feature_timeout_ms,
    )
    return Runtime(
        decisions=decisions,
        challenges=_challenge_service(
            settings,
            journal,
            challenge_store,
            idem,
            challenge_locks or InMemoryIdempotencyStore(ttl=challenge_lock_ttl(settings)),
            prices,
            consumers,
            policies,
        ),
        inspection=InspectionService(
            audit=audit_log, costs=cost_ledger, challenges=challenge_store, consumers=consumers
        ),
        # Memory mode is for local runs and tests: the SYNTHETIC demo keys are accepted.
        authenticator=Authenticator(keys=api_keys or demo_api_key_store()),
        showback=ShowbackService(costs=cost_ledger, consumers=consumers),
        explanations=_explanations(
            settings, llm, agent_store, audit_log, journal, prices, consumers
        ),
    )


#: Deterministic answers of the ``fake`` backend, per agent (demos, CI).
FAKE_TEMPLATES: dict[str, Callable[[LlmRequest], str]] = {
    EXPLAINER: template_answer,
    CASE_REVIEWER: template_opinion,
    POLICY_OPTIMIZER: template_suggestion,
}


def fake_answer(request: LlmRequest) -> str:
    template = FAKE_TEMPLATES.get(request.purpose)
    if template is None:
        msg = f"the fake LLM has no template for {request.purpose!r}"
        raise LlmUnavailableError(msg)
    return template(request)


def llm_client(settings: Settings) -> LlmClient | None:
    """The configured model client: none, the template fake, or the real API."""
    if settings.llm_backend == "fake":
        return FakeLlm(fake_answer)
    if settings.llm_backend == "anthropic":
        return AnthropicLlm(timeout_s=settings.llm_timeout_s)
    return None


def _explanations(
    settings: Settings,
    llm: LlmClient | None,
    agent_store: AgentStore | None,
    audit_log: AuditLog,
    journal: DecisionJournal,
    prices: PriceCatalog,
    consumers: ConsumerRegistry,
) -> ExplanationService | None:
    llm = llm or llm_client(settings)
    if llm is None:
        return None
    if agent_store is None:
        if not isinstance(audit_log, InMemoryAuditLog):
            msg = "an agent store is required with persistent storage"
            raise ValueError(msg)
        # Same audit log as the journal: one hash chain for LLM calls and agent runs.
        agent_store = InMemoryAgentStore(audit_log)
    gateway = LlmGateway(
        client=llm,
        consumers=consumers,
        prices=prices,
        journal=journal,
        timeout_s=settings.llm_timeout_s,
    )
    return ExplanationService(
        audit=audit_log,
        runner=AgentRunner(gateway=gateway, store=agent_store),
        store=agent_store,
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
        policies=runtime.decisions.policies,
        feature_store=runtime.decisions.feature_store,
        feature_timeout_ms=runtime.decisions.feature_timeout_ms,
    )


@asynccontextmanager
async def app_runtime(settings: Settings) -> AsyncIterator[Runtime]:
    """Open the configured backends for the app's lifetime and close them on shutdown."""
    async with AsyncExitStack() as stack:
        stores: Stores | None = None
        idempotency: IdempotencyStore | None = None
        challenge_locks: IdempotencyStore | None = None
        prices: PriceCatalog | None = None
        consumers: ConsumerRegistry | None = None
        api_keys: ApiKeyStore | None = None
        policies: PolicyRegistry | None = None
        features: FeatureStore | None = None
        agent_store: AgentStore | None = None
        pix_volume: PixVolumeStore | None = None
        if settings.storage_backend == "postgres":
            engine = create_engine(settings.database_url)
            stack.push_async_callback(engine.dispose)
            stores = (
                PostgresAuditLog(engine),
                PostgresCostLedger(engine),
                PostgresDecisionJournal(engine),
                PostgresChallengeStore(engine),
            )
            prices = PostgresPriceCatalog(PostgresPriceRepository(engine))
            await _serve_refreshed(prices, "prices catalog", settings, stack)
            consumers = PostgresConsumerRegistry(PostgresConsumerRepository(engine))
            await _serve_refreshed(consumers, "consumers registry", settings, stack)
            api_keys = PostgresApiKeyStore(PostgresApiKeyRepository(engine))
            await _serve_refreshed(api_keys, "apikeys store", settings, stack, allow_empty=True)
            policies = PostgresPolicyRegistry(PostgresPolicyRepository(engine))
            await _serve_refreshed(policies, "policies (no active version)", settings, stack)
            agent_store = PostgresAgentStore(engine)
        if settings.idempotency_backend == "redis":
            client = Redis.from_url(settings.redis_url)
            stack.push_async_callback(client.aclose)
            idempotency = RedisIdempotencyStore(client)
            # Shared across processes: one dispatch/verification per challenge at a time.
            challenge_locks = RedisIdempotencyStore(
                client, ttl=challenge_lock_ttl(settings), prefix="aao:challenge-lock"
            )
            # Shared too: the new-account Pix limit sees every process's Pix (ADR-0028).
            pix_volume = RedisPixVolumeStore(client)
        if settings.shadow_scoring:
            feature_client = Redis.from_url(settings.redis_url)
            stack.push_async_callback(feature_client.aclose)
            features = RedisFeatureStore(
                feature_client, ttl=timedelta(hours=settings.feature_ttl_hours)
            )
        yield build_runtime(
            settings,
            stores=stores,
            idempotency=idempotency,
            challenge_locks=challenge_locks,
            prices=prices,
            consumers=consumers,
            api_keys=api_keys,
            policies=policies,
            features=features,
            agent_store=agent_store,
            pix_volume=pix_volume,
        )


class _Refreshable(Protocol):
    async def refresh(self) -> int: ...

    async def refresh_forever(self, interval_seconds: float) -> None: ...


async def _serve_refreshed(
    catalog: _Refreshable,
    name: str,
    settings: Settings,
    stack: AsyncExitStack,
    *,
    allow_empty: bool = False,
) -> None:
    """Load a catalog before serving (fail fast if empty) and keep it refreshed."""
    if await catalog.refresh() == 0 and not allow_empty:
        msg = f"{name} is empty: run `python -m orchestrator.cli {name.split()[0]} seed ...`"
        raise RuntimeError(msg)
    task = asyncio.create_task(catalog.refresh_forever(settings.catalog_refresh_seconds))

    async def _stop() -> None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    stack.push_async_callback(_stop)
