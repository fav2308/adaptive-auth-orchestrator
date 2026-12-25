"""Composition root: wires ports to adapters from settings."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Protocol

from redis.asyncio import Redis

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore
from orchestrator.adapters.agent_store_postgres import PostgresAgentStore
from orchestrator.adapters.api_keys_memory import demo_api_key_store
from orchestrator.adapters.api_keys_postgres import PostgresApiKeyRepository, PostgresApiKeyStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.behavior_baseline_memory import InMemoryBehaviorBaselineStore
from orchestrator.adapters.behavior_baseline_redis import RedisBehaviorBaselineStore
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.consumer_registry_postgres import (
    PostgresConsumerRegistry,
    PostgresConsumerRepository,
)
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.demo_profiles import (
    BANK_DEVICE_PROFILES,
    BANK_SIM_PROFILES,
    DEMO_BIOMETRIC_CAPTURES,
    DEMO_BUREAU_CAPTURES,
    DEMO_BUREAU_CHECKED_SUBJECTS,
    DEMO_DEVICES,
    DEMO_FAILING_DEVICES,
    DEMO_FAILING_SUBJECTS,
    DEMO_NO_FACE_SUBJECTS,
    DEMO_SIM_SWAPS,
    DEMO_SUBJECTS,
)
from orchestrator.adapters.factor_simulators import (
    BiometricsSimulator,
    FaceBureauSimulator,
    OtpSimulator,
    TransactionalPasswordSimulator,
)
from orchestrator.adapters.feature_store_memory import InMemoryFeatureStore
from orchestrator.adapters.feature_store_redis import RedisFeatureStore
from orchestrator.adapters.idempotency_memory import InMemoryIdempotencyStore
from orchestrator.adapters.idempotency_redis import RedisIdempotencyStore
from orchestrator.adapters.identity_vault_memory import InMemoryIdentityVault
from orchestrator.adapters.identity_vault_postgres import PostgresIdentityVault
from orchestrator.adapters.llm_anthropic import AnthropicLlm
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.llm_tracer_langfuse import LangfuseTracer
from orchestrator.adapters.operator_keys_memory import demo_operator_key_store
from orchestrator.adapters.operator_keys_postgres import (
    PostgresOperatorKeyRepository,
    PostgresOperatorKeyStore,
)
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
from orchestrator.adapters.review_store_memory import InMemoryReviewStore
from orchestrator.adapters.review_store_postgres import PostgresReviewStore
from orchestrator.adapters.simulators import (
    BureauSimulator,
    DeviceFingerprintSimulator,
    SimSwapSimulator,
    SimulatorConfig,
    calibrated_profiles,
)
from orchestrator.adapters.sla_catalog_file import select_sla, shipped_sla_catalogs
from orchestrator.agents.case_review import AGENT as CASE_REVIEWER
from orchestrator.agents.case_review import CaseReviewService, template_opinion
from orchestrator.agents.explainer import AGENT as EXPLAINER
from orchestrator.agents.explainer import ExplanationService, template_answer
from orchestrator.agents.pattern_investigator import AGENT as PATTERN_INVESTIGATOR
from orchestrator.agents.pattern_investigator import template_hypotheses
from orchestrator.agents.policy_optimizer import AGENT as POLICY_OPTIMIZER
from orchestrator.agents.policy_optimizer import template_suggestion
from orchestrator.agents.runtime import AgentRunner
from orchestrator.application.auth import Authenticator, OperatorAuthenticator
from orchestrator.application.challenge_service import LOCK_TTL, ChallengeService
from orchestrator.application.clock import utc_now
from orchestrator.application.customer_search import CustomerSearch
from orchestrator.application.decision_explorer import DecisionExplorer
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.enrichment import Enricher
from orchestrator.application.identity import CpfProtector, IdentityService, PiiKeys
from orchestrator.application.inspection import InspectionService
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.application.operations import FinopsService, ReviewDesk
from orchestrator.application.overview import OverviewService
from orchestrator.application.review_status import ReviewStatusService
from orchestrator.application.showback import ShowbackService
from orchestrator.config import Settings, check_inspect
from orchestrator.domain.demo_directives import check_demo_scenarios
from orchestrator.domain.factors import FACE_BUREAU_SPEC
from orchestrator.domain.llm import LlmRequest
from orchestrator.domain.pix_review import PixReviewDeadline
from orchestrator.domain.sla import (
    SlaCatalog,
    Timeouts,
    budget_stages,
    check_budget,
    derive_timeouts,
)
from orchestrator.infra.db import create_engine
from orchestrator.ports.agent_store import AgentStore
from orchestrator.ports.api_keys import ApiKeyStore
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.behavior_baseline import BehaviorBaselineStore
from orchestrator.ports.challenge_store import ChallengeStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.features import FeatureStore
from orchestrator.ports.idempotency import IdempotencyStore
from orchestrator.ports.identity_vault import IdentityVault
from orchestrator.ports.llm import LlmClient, LlmUnavailableError
from orchestrator.ports.operator_keys import OperatorKeyStore
from orchestrator.ports.pix_volume import PixVolumeStore
from orchestrator.ports.policy_registry import PolicyRegistry
from orchestrator.ports.price_catalog import PriceCatalog
from orchestrator.ports.review_store import ReviewStore


@dataclass(frozen=True)
class Runtime:
    """Everything the API needs, built once per process."""

    decisions: DecisionService
    #: CPF sent with decisions, sealed and blind-indexed (ADR-0051).
    identity: IdentityService
    #: The analyst's search, by CPF or case id (ADR-0051).
    search: CustomerSearch
    challenges: ChallengeService
    inspection: InspectionService
    authenticator: Authenticator
    showback: ShowbackService
    #: Operators of the dashboard (ADR-0038): their own keys, with a role.
    operators: OperatorAuthenticator
    #: FinOps view of every cost center (ADR-0039).
    finops: FinopsService
    #: Decision explorer and trace for operators (ADR-0045).
    explorer: DecisionExplorer
    #: Overview of the dashboard, per role (ADR-0046).
    overview: OverviewService
    #: ``None`` when ``llm_backend`` is ``off``: the explanation endpoint answers 503.
    explanations: ExplanationService | None = None
    #: Review status for consumers (ADR-0034); ``None`` without a review store: 503.
    reviews: ReviewStatusService | None = None
    #: Review queue for analysts (ADR-0039); ``None`` without review or agent store: 503.
    review_desk: ReviewDesk | None = None


#: Storage handles: audit log, cost ledger, journal (atomic writer) and challenge reads.
Stores = tuple[AuditLog, CostLedger, DecisionJournal, ChallengeStore]


def _sla_catalog(settings: Settings) -> SlaCatalog:
    return select_sla(shipped_sla_catalogs(), version=settings.sla_version, at=utc_now())


def simulator_config(settings: Settings) -> SimulatorConfig:
    """Failure rate, seed and, with ``sim_latency_profile=sla``, the calibrated latencies."""
    profiles = (
        calibrated_profiles(_sla_catalog(settings)) if settings.sim_latency_profile == "sla" else {}
    )
    return SimulatorConfig(
        failure_rate=settings.sim_failure_rate,
        seed=settings.sim_seed,
        profiles=profiles,
        latency_scale=settings.sim_latency_scale,
    )


def resolve_timeouts(settings: Settings) -> Timeouts:
    """Timeouts from the SLA catalog's p99 (ADR-0030), with the operator's overrides.

    Raises ``SlaBudgetError`` when the decision's sequential stages, at their worst, do not
    fit ``decision_timeout_ms``: the process must not start with a budget it cannot keep.
    """
    contracted = derive_timeouts(_sla_catalog(settings))
    timeouts = Timeouts(
        device_ms=settings.provider_timeout_ms or contracted.device_ms,
        bureau_ms=settings.provider_timeout_ms or contracted.bureau_ms,
        sim_check_ms=settings.sim_check_timeout_ms or contracted.sim_check_ms,
        face_enrollment_ms=settings.face_enrollment_timeout_ms or contracted.face_enrollment_ms,
        factor_ms=settings.factor_timeout_ms or contracted.factor_ms,
        face_bureau_ms=settings.face_bureau_timeout_ms or contracted.face_bureau_ms,
    )
    stages = budget_stages(
        timeouts,
        feature_ms=settings.feature_timeout_ms if settings.shadow_scoring else 0,
        baseline_ms=settings.baseline_timeout_ms if settings.shadow_scoring else 0,
        pix_volume_ms=settings.pix_volume_timeout_ms,
        shadow_ms=settings.shadow_timeout_ms,
        reserve_ms=settings.decision_compute_reserve_ms,
    )
    check_budget(stages, settings.decision_timeout_ms)
    return timeouts


def _enricher(
    settings: Settings,
    prices: PriceCatalog,
    timeouts: Timeouts,
    sims: SimulatorConfig,
    biometrics: BiometricsSimulator,
) -> Enricher:
    return Enricher(
        device=DeviceFingerprintSimulator(
            config=replace(sims, latency_ms=settings.sim_device_latency_ms),
            overrides=DEMO_DEVICES,
            prefix_profiles=BANK_DEVICE_PROFILES,
            failing_keys=DEMO_FAILING_DEVICES,
        ),
        bureau=BureauSimulator(
            config=replace(sims, latency_ms=settings.sim_bureau_latency_ms),
            overrides=DEMO_SUBJECTS,
            failing_keys=DEMO_FAILING_SUBJECTS,
        ),
        prices=prices,
        timeout_ms=max(timeouts.device_ms, timeouts.bureau_ms),
        device_timeout_ms=timeouts.device_ms,
        bureau_timeout_ms=timeouts.bureau_ms,
        sim=SimSwapSimulator(
            config=replace(sims, latency_ms=settings.sim_simswap_latency_ms),
            overrides=DEMO_SIM_SWAPS,
            prefix_profiles=BANK_SIM_PROFILES,
        ),
        sim_timeout_ms=timeouts.sim_check_ms,
        face=biometrics,
        face_timeout_ms=timeouts.face_enrollment_ms,
    )


def _biometrics(sims: SimulatorConfig) -> BiometricsSimulator:
    return BiometricsSimulator(
        config=sims,
        overrides=DEMO_BIOMETRIC_CAPTURES,
        not_enrolled=DEMO_NO_FACE_SUBJECTS,
        bureau_checked=DEMO_BUREAU_CHECKED_SUBJECTS,
    )


def _challenge_service(
    sims: SimulatorConfig,
    biometrics: BiometricsSimulator,
    timeouts: Timeouts,
    journal: DecisionJournal,
    store: ChallengeStore,
    idem: IdempotencyStore,
    locks: IdempotencyStore,
    prices: PriceCatalog,
    consumers: ConsumerRegistry,
    policies: PolicyRegistry,
    baseline: BehaviorBaselineStore | None = None,
    baseline_timeout_ms: int = 20,
) -> ChallengeService:
    return ChallengeService(
        challenges=store,
        otp=OtpSimulator(config=sims),
        biometrics=biometrics,
        password=TransactionalPasswordSimulator(config=sims),
        prices=prices,
        consumers=consumers,
        journal=journal,
        idempotency=idem,
        locks=locks,
        timeout_ms=timeouts.factor_ms,
        suspensions=store,
        policies=policies,
        face_bureau=FaceBureauSimulator(config=sims, overrides=DEMO_BUREAU_CAPTURES),
        face_enroller=biometrics,
        bureau_spec=FACE_BUREAU_SPEC,
        face_bureau_timeout_ms=timeouts.face_bureau_ms,
        baseline=baseline,
        baseline_timeout_ms=baseline_timeout_ms,
    )


def challenge_lock_ttl(timeouts: Timeouts) -> timedelta:
    """Long enough for the slowest step: a dispatch (two sends at the factor timeout), or a
    bureau selfie and its enrollment (ADR-0031), with margin."""
    slowest = max(timeouts.factor_ms * 5, (timeouts.face_bureau_ms + timeouts.factor_ms) * 3)
    return max(LOCK_TTL, timedelta(milliseconds=slowest))


def build_runtime(
    settings: Settings,
    *,
    stores: Stores | None = None,
    idempotency: IdempotencyStore | None = None,
    challenge_locks: IdempotencyStore | None = None,
    prices: PriceCatalog | None = None,
    consumers: ConsumerRegistry | None = None,
    api_keys: ApiKeyStore | None = None,
    operator_keys: OperatorKeyStore | None = None,
    policies: PolicyRegistry | None = None,
    features: FeatureStore | None = None,
    llm: LlmClient | None = None,
    agent_store: AgentStore | None = None,
    pix_volume: PixVolumeStore | None = None,
    reviews: ReviewStore | None = None,
    identities: IdentityVault | None = None,
    baseline: BehaviorBaselineStore | None = None,
) -> Runtime:
    """Build the runtime; storage defaults to in-memory adapters shared by all services.

    With ``shadow_scoring`` on and no feature store given, an empty in-memory store is used:
    scorer v2 then sees every subject and device as having no history. Likewise an empty
    in-memory cadence baseline (scorer v4, ADR-0052); without ``shadow_scoring`` no baseline is
    read or written (no behavioral biometrics are kept for nothing).

    Raises ``DemoDirectivesForbiddenError`` with ``demo_scenarios`` in production, and
    ``InspectForbiddenError`` with ``inspect_enabled`` in production.
    """
    check_demo_scenarios(settings.environment, settings.demo_scenarios)
    check_inspect(settings.environment, settings.inspect_enabled)
    if stores is None:
        audit, costs, challenges = (
            InMemoryAuditLog(),
            InMemoryCostLedger(),
            InMemoryChallengeStore(),
        )
        stores = (audit, costs, InMemoryDecisionJournal(audit, costs, challenges), challenges)
    audit_log, cost_ledger, journal, challenge_store = stores
    if agent_store is None and isinstance(audit_log, InMemoryAuditLog):
        # Same audit log as the journal: one hash chain for LLM calls and agent runs.
        agent_store = InMemoryAgentStore(audit_log)
    timeouts = resolve_timeouts(settings)
    sims = simulator_config(settings)
    idem = idempotency or InMemoryIdempotencyStore()
    prices = prices or synthetic_price_catalog()
    consumers = consumers or synthetic_registry()
    policies = policies or InMemoryPolicyRegistry()
    # One provider store: a face enrolled by a bureau selfie is what later lookups see.
    biometrics = _biometrics(sims)
    cadence = (baseline or InMemoryBehaviorBaselineStore()) if settings.shadow_scoring else None
    decisions = DecisionService(
        consumers=consumers,
        enricher=_enricher(settings, prices, timeouts, sims, biometrics),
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
        baseline=cadence,
        baseline_timeout_ms=settings.baseline_timeout_ms,
        demo_scenarios=settings.demo_scenarios,
        environment=settings.environment,
        bureau_selfie=FACE_BUREAU_SPEC,
        face_onboarding_since=settings.face_onboarding_since,
        pix_review_deadline=PixReviewDeadline(
            day_minutes=settings.pix_review_deadline_day_minutes,
            night_minutes=settings.pix_review_deadline_night_minutes,
        ),
    )
    if reviews is None and isinstance(audit_log, InMemoryAuditLog):
        # In memory, a review store over the same audit log as the decisions.
        reviews = InMemoryReviewStore(audit_log)
    review_store = reviews
    runner = _agent_runner(settings, llm, agent_store, journal, prices, consumers)
    finops = FinopsService(costs=cost_ledger, consumers=consumers, agents=agent_store)
    identity = IdentityService(
        vault=identities or InMemoryIdentityVault(),
        protector=CpfProtector(pii_keys(settings)),
    )
    return Runtime(
        decisions=decisions,
        identity=identity,
        search=CustomerSearch(audit=audit_log, identity=identity, reviews=review_store),
        challenges=_challenge_service(
            sims,
            biometrics,
            timeouts,
            journal,
            challenge_store,
            idem,
            challenge_locks or InMemoryIdempotencyStore(ttl=challenge_lock_ttl(timeouts)),
            prices,
            consumers,
            policies,
            cadence,
            settings.baseline_timeout_ms,
        ),
        inspection=InspectionService(
            audit=audit_log,
            costs=cost_ledger,
            challenges=challenge_store,
            consumers=consumers,
            agents=agent_store,
        ),
        # Memory mode is for local runs and tests: the SYNTHETIC demo keys are accepted.
        authenticator=Authenticator(keys=api_keys or demo_api_key_store()),
        showback=ShowbackService(costs=cost_ledger, consumers=consumers),
        # Likewise the SYNTHETIC demo operator keys (ADR-0038).
        operators=OperatorAuthenticator(keys=operator_keys or demo_operator_key_store()),
        finops=finops,
        explorer=DecisionExplorer(audit=audit_log, costs=cost_ledger),
        overview=OverviewService(
            audit=audit_log, costs=cost_ledger, finops=finops, reviews=review_store
        ),
        explanations=(
            ExplanationService(audit=audit_log, runner=runner, store=agent_store)
            if runner is not None and agent_store is not None
            else None
        ),
        reviews=_review_status(audit_log, review_store),
        review_desk=(
            ReviewDesk(
                reviews=CaseReviewService(
                    audit=audit_log,
                    reviews=review_store,
                    store=agent_store,
                    consumers=consumers,
                    runner=runner,
                ),
                idempotency=idem,
                identity=identity,
            )
            if review_store is not None and agent_store is not None
            else None
        ),
    )


def pii_keys(settings: Settings) -> PiiKeys:
    """The CPF keys; outside ``environment=local`` they must be set, or nothing starts."""
    return PiiKeys.from_settings(
        settings.environment,
        settings.pii_encryption_keys.get_secret_value() if settings.pii_encryption_keys else None,
        settings.pii_index_key.get_secret_value() if settings.pii_index_key else None,
    )


def _review_status(audit_log: AuditLog, reviews: ReviewStore | None) -> ReviewStatusService | None:
    """Over the same audit log as the decisions."""
    return ReviewStatusService(audit=audit_log, reviews=reviews) if reviews else None


#: Deterministic answers of the ``fake`` backend, per agent (demos, CI).
FAKE_TEMPLATES: dict[str, Callable[[LlmRequest], str]] = {
    EXPLAINER: template_answer,
    CASE_REVIEWER: template_opinion,
    POLICY_OPTIMIZER: template_suggestion,
    PATTERN_INVESTIGATOR: template_hypotheses,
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


def llm_tracer(settings: Settings) -> LangfuseTracer | None:
    """The Langfuse tracer when host and both keys are set (ADR-0037); ``None``: off."""
    parts = (settings.langfuse_host, settings.langfuse_public_key, settings.langfuse_secret_key)
    if not any(parts):
        return None
    if not all(parts) or settings.langfuse_secret_key is None:
        msg = "set AAO_LANGFUSE_HOST, AAO_LANGFUSE_PUBLIC_KEY and AAO_LANGFUSE_SECRET_KEY together"
        raise ValueError(msg)
    return LangfuseTracer(
        str(settings.langfuse_host),
        str(settings.langfuse_public_key),
        settings.langfuse_secret_key.get_secret_value(),
        timeout_s=settings.langfuse_timeout_s,
    )


def _agent_runner(
    settings: Settings,
    llm: LlmClient | None,
    agent_store: AgentStore | None,
    journal: DecisionJournal,
    prices: PriceCatalog,
    consumers: ConsumerRegistry,
) -> AgentRunner | None:
    """One runner for the API's agents (explainer, case reviewer); ``None`` without an LLM."""
    llm = llm or llm_client(settings)
    if llm is None:
        return None
    if agent_store is None:
        msg = "an agent store is required with persistent storage"
        raise ValueError(msg)
    gateway = LlmGateway(
        client=llm,
        consumers=consumers,
        prices=prices,
        journal=journal,
        timeout_s=settings.llm_timeout_s,
        tracer=llm_tracer(settings),
        tracer_timeout_s=settings.langfuse_timeout_s,
    )
    return AgentRunner(gateway=gateway, store=agent_store)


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
        baseline=runtime.decisions.baseline,
        baseline_timeout_ms=runtime.decisions.baseline_timeout_ms,
        demo_scenarios=runtime.decisions.demo_scenarios,
        environment=runtime.decisions.environment,
        bureau_selfie=runtime.decisions.bureau_selfie,
        face_onboarding_since=runtime.decisions.face_onboarding_since,
        pix_review_deadline=runtime.decisions.pix_review_deadline,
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
        operator_keys: OperatorKeyStore | None = None
        policies: PolicyRegistry | None = None
        features: FeatureStore | None = None
        agent_store: AgentStore | None = None
        pix_volume: PixVolumeStore | None = None
        reviews: ReviewStore | None = None
        identities: IdentityVault | None = None
        baseline: BehaviorBaselineStore | None = None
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
            operator_keys = PostgresOperatorKeyStore(PostgresOperatorKeyRepository(engine))
            await _serve_refreshed(
                operator_keys, "operators store", settings, stack, allow_empty=True
            )
            policies = PostgresPolicyRegistry(PostgresPolicyRepository(engine))
            await _serve_refreshed(policies, "policies (no active version)", settings, stack)
            agent_store = PostgresAgentStore(engine)
            reviews = PostgresReviewStore(engine)
            identities = PostgresIdentityVault(engine)
        if settings.idempotency_backend == "redis":
            client = Redis.from_url(settings.redis_url)
            stack.push_async_callback(client.aclose)
            idempotency = RedisIdempotencyStore(client)
            # Shared across processes: one dispatch/verification per challenge at a time.
            challenge_locks = RedisIdempotencyStore(
                client,
                ttl=challenge_lock_ttl(resolve_timeouts(settings)),
                prefix="aao:challenge-lock",
            )
            # Shared too: the new-account Pix limit sees every process's Pix (ADR-0028).
            pix_volume = RedisPixVolumeStore(client)
        if settings.shadow_scoring:
            feature_client = Redis.from_url(settings.redis_url)
            stack.push_async_callback(feature_client.aclose)
            features = RedisFeatureStore(
                feature_client, ttl=timedelta(hours=settings.feature_ttl_hours)
            )
            # Scorer v4's cadence baseline (ADR-0052 §4): shared, with its idle TTL.
            baseline = RedisBehaviorBaselineStore(feature_client)
        yield build_runtime(
            settings,
            stores=stores,
            idempotency=idempotency,
            challenge_locks=challenge_locks,
            prices=prices,
            consumers=consumers,
            api_keys=api_keys,
            operator_keys=operator_keys,
            policies=policies,
            features=features,
            agent_store=agent_store,
            pix_volume=pix_volume,
            reviews=reviews,
            identities=identities,
            baseline=baseline,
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
