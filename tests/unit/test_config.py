import pytest

from orchestrator.config import Settings, get_settings


def test_defaults_enforce_decision_budget() -> None:
    settings = Settings()
    assert settings.decision_timeout_ms == 300
    assert settings.provider_timeout_ms < settings.decision_timeout_ms


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AAO_ENVIRONMENT", "test")
    get_settings.cache_clear()
    assert get_settings().environment == "test"
    get_settings.cache_clear()
