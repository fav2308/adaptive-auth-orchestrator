import pytest

from orchestrator.config import Settings, get_settings


def test_defaults_enforce_decision_budget() -> None:
    settings = Settings()
    assert settings.decision_timeout_ms == 300
    # Provider timeouts come from the SLA catalog unless overridden (ADR-0030).
    assert settings.provider_timeout_ms is None
    assert settings.sla_version is None


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AAO_ENVIRONMENT", "test")
    get_settings.cache_clear()
    assert get_settings().environment == "test"
    get_settings.cache_clear()
