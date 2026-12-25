"""Application settings, loaded from environment variables (12-factor)."""

from datetime import UTC, datetime
from functools import lru_cache
from typing import Literal

from pydantic import AwareDatetime, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class InspectForbiddenError(ValueError):
    """``/inspect`` has no authentication: the process refuses to start with it in production."""


def check_inspect(environment: str, enabled: bool) -> None:
    """Raises ``InspectForbiddenError`` when the inspection page is on in production."""
    if enabled and environment.strip().lower() == "production":
        msg = "AAO_INSPECT_ENABLED=true is not allowed with AAO_ENVIRONMENT=production"
        raise InspectForbiddenError(msg)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AAO_", env_file=".env", extra="ignore")

    environment: str = "local"
    log_level: str = "INFO"
    database_url: str = "postgresql://orchestrator:orchestrator@postgres:5432/orchestrator"
    redis_url: str = "redis://redis:6379/0"

    # Where facts and idempotency keys live. "memory" is for local runs and unit tests only.
    storage_backend: Literal["memory", "postgres"] = "memory"
    idempotency_backend: Literal["memory", "redis"] = "memory"

    # Local inspection page (/inspect). No authentication: refused in production (startup fails).
    inspect_enabled: bool = False

    # Decision engine guardrails (see ADR-0002). The budget every sequential stage of a
    # decision must fit in, its worst case included (ADR-0030); a reserve for its own work.
    decision_timeout_ms: int = 300
    decision_compute_reserve_ms: int = 10
    # Provider SLAs (ADR-0030): timeouts come from the contracted p99 of the catalog in
    # force (or this version). Each *_timeout_ms below overrides it when set; the budget
    # check applies either way and the process refuses to start when it fails.
    sla_version: str | None = None
    # Device and bureau lookups (enrichment, in parallel).
    provider_timeout_ms: int | None = None
    # Carrier SIM check (ADR-0026): only before an OTP, after enrichment.
    sim_check_timeout_ms: int | None = None
    # Face enrollment lookup before a face challenge (ADR-0027).
    face_enrollment_timeout_ms: int | None = None
    # Rolling Pix volume of new accounts (ADR-0028): Redis with AAO_IDEMPOTENCY_BACKEND=redis.
    pix_volume_timeout_ms: int = 20
    # Shadow policy (ADR-0029): the whole shadow path, audit only, under its own budget.
    shadow_timeout_ms: int = 50
    # Factor providers (OTP, biometrics) run after the decision, outside its budget.
    factor_timeout_ms: int | None = None
    # Face bureau (ADR-0031), in a challenge too; default: its contracted p99.
    face_bureau_timeout_ms: int | None = None
    #: Since when onboarding enrolls a face checked against the face bureau (ADR-0032): an
    #: account opened from then on must have one. SYNTHETIC date, the bureau's go-live.
    face_onboarding_since: AwareDatetime | None = datetime(2026, 12, 17, tzinfo=UTC)
    #: Deadline of a Pix held for manual review (ADR-0034): by day (06:00-20:00 Brasília) and
    #: at night, in minutes. The Central Bank's fraud-analysis window; to confirm with legal.
    pix_review_deadline_day_minutes: int = Field(default=30, ge=1, le=1440)
    pix_review_deadline_night_minutes: int = Field(default=60, ge=1, le=1440)

    # CPF sent with a decision (ADR-0051): sealed with AES-256-GCM, found by a blind index.
    # Encryption keys as "id:base64[,id:base64...]" (32 bytes each; the first one seals, any
    # can open) and a separate 32-byte index key, base64. Required outside environment=local;
    # locally, fixed SYNTHETIC keys are used. New key: `python -m orchestrator.cli pii-key`.
    pii_encryption_keys: SecretStr | None = None
    pii_index_key: SecretStr | None = None

    # Postgres-backed catalogs (prices, consumers) are served from memory and reloaded
    # at this interval; a deactivated consumer is rejected within one interval.
    catalog_refresh_seconds: float = 30.0

    # Online feature store (ADR-0015): values older than this expire and become "unknown".
    feature_ttl_hours: int = 72
    # Scorer v2 in shadow (ADR-0016): reads features from Redis (redis_url) and writes its
    # result to the audit trail only. The read runs alongside enrichment, under this timeout.
    shadow_scoring: bool = False
    feature_timeout_ms: int = 20
    # Scorer v4 in shadow (ADR-0052): the typing cadence baseline (Redis, redis_url) and the
    # Pix count of the last hour are read alongside enrichment, under this timeout.
    baseline_timeout_ms: int = Field(default=20, ge=1)
    # Demo scenario directives for the simulators (ADR-0052 §3): only for a consumer with
    # demo=true, and never with environment=production (the process refuses to start).
    demo_scenarios: bool = False

    # LLM for the out-of-band agents (ADR-0018, ADR-0020). "off" disables the explanation
    # endpoint; "fake" answers from a deterministic template (demos, CI); "anthropic" calls
    # the real API with the credentials of this machine (`ant auth login` or
    # ANTHROPIC_API_KEY), never stored here.
    llm_backend: Literal["off", "fake", "anthropic"] = "off"
    llm_timeout_s: float = 120.0
    # LLM tracing to a self-hosted Langfuse (ADR-0037): off unless the host and both keys are
    # set. Masked text only; best effort under its own timeout; traces older than the
    # retention are deleted by `tracing purge`.
    langfuse_host: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_timeout_s: float = Field(default=2.0, gt=0)
    trace_retention_days: int = Field(default=30, ge=1)

    # Provider simulators (ADR-0004); synthetic values
    sim_device_latency_ms: int = 20
    sim_bureau_latency_ms: int = 40
    sim_simswap_latency_ms: int = 30
    sim_failure_rate: float = 0.0
    sim_seed: int = 42
    # "sla": each simulated service samples its latency from a profile calibrated on its
    # contract (ADR-0030), and the fixed latencies above are ignored. "fixed": the fixed ones.
    sim_latency_profile: Literal["fixed", "sla"] = "fixed"
    #: With "sla": multiplies every sampled latency (above 1 simulates a slow provider).
    sim_latency_scale: float = Field(default=1.0, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
