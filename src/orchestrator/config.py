"""Application settings, loaded from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AAO_", env_file=".env", extra="ignore")

    environment: str = "local"
    log_level: str = "INFO"
    database_url: str = "postgresql://orchestrator:orchestrator@postgres:5432/orchestrator"
    redis_url: str = "redis://redis:6379/0"

    # Decision engine guardrails (see ADR-0002)
    decision_timeout_ms: int = 300
    provider_timeout_ms: int = 150


@lru_cache
def get_settings() -> Settings:
    return Settings()
