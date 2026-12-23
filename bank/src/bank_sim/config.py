"""Bank settings, from ``BANK_*`` environment variables. SYNTHETIC defaults for local runs."""

from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PRODUCTION = "production"
LOCAL = "local"

#: Public SYNTHETIC values, accepted only with ``BANK_ENVIRONMENT=local`` (ADR-0010 style).
DEMO_AAO_API_KEY = "aao_demobank0_demo-bank-app-synthetic-not-secret-000"
DEMO_DEVICE_KEY = "bank-device-key-synthetic-not-secret-0000"
DEMO_SERVER_SECRET = "bank-server-secret-synthetic-not-secret-00"  # noqa: S105
#: The orchestrator's OTP simulator accepts this code (its README); demo mode shows it.
DEMO_OTP_CODE = "123456"


class UnsafeSettingsError(ValueError):
    """The settings would expose demo behaviour or public secrets outside local/demo use."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BANK_", extra="ignore")

    environment: str = LOCAL
    #: Postgres (``postgresql://...``); unset: an in-memory store (tests, quick runs).
    database_url: str | None = None

    # The orchestrator (consumer ``bank-app``).
    aao_base_url: str = "http://localhost:8000"
    aao_api_key: SecretStr = SecretStr(DEMO_AAO_API_KEY)
    aao_timeout_s: float = Field(default=2.0, gt=0)
    aao_cost_center: str = "CC-5500"
    aao_business_unit: str = "digital-bank"

    #: HMAC key of ``device_id`` (the orchestrator never sees an install id).
    device_key: SecretStr = SecretStr(DEMO_DEVICE_KEY)
    #: Derives session and flow tokens and keys the idempotency fingerprints.
    server_secret: SecretStr = SecretStr(DEMO_SERVER_SECRET)

    #: Demo mode: scenario signals accepted, the demo endpoints and the demo OTP code shown.
    #: Refused with ``BANK_ENVIRONMENT=production``.
    demo: bool = False
    demo_otp_code: str = DEMO_OTP_CODE
    #: Whether the orchestrator this bank calls accepts scenario events and applies their
    #: directives (it runs with ``AAO_DEMO_SCENARIOS=true``, as the compose demo does). A
    #: declaration for the demo panel (``GET /v1/demo``), not probed: set it to ``false`` when
    #: the orchestrator runs without that flag (it then refuses scenario events, 5.2b).
    demo_directives: bool = True

    # Product defaults approved in ADR-0052 (q3, q4).
    session_idle_minutes: int = Field(default=10, ge=1)
    #: Absolute session lifetime, however active (QA 5.3 m7; open question for the PM).
    session_max_hours: int = Field(default=12, ge=1)
    max_bound_installs: int = Field(default=2, ge=1)
    # Password attempts (design CHL-01: 3 tries), then a temporary lock (open question).
    password_lock_after: int = Field(default=3, ge=1)
    password_lock_minutes: int = Field(default=15, ge=1)

    # SYNTHETIC money values (open questions for the PM).
    opening_balance_brl: Decimal = Decimal("1000.00")
    credit_monthly_rate: Decimal = Decimal("0.0249")
    pix_day_per_pix_brl: Decimal = Decimal("5000.00")
    pix_day_per_day_brl: Decimal = Decimal("20000.00")
    pix_night_per_pix_brl: Decimal = Decimal("5000.00")
    pix_night_per_day_brl: Decimal = Decimal("20000.00")

    # argon2id cost (tests lower it; the defaults are argon2-cffi's).
    argon2_time_cost: int = Field(default=3, ge=1)
    argon2_memory_kib: int = Field(default=65536, ge=64)

    def check(self) -> None:
        """Raises ``UnsafeSettingsError``: no demo in production, no public secret outside
        local."""
        env = self.environment.strip().lower()
        if self.demo and env == PRODUCTION:
            msg = "BANK_DEMO=true is not allowed with BANK_ENVIRONMENT=production"
            raise UnsafeSettingsError(msg)
        if env != LOCAL:
            public = {
                "BANK_AAO_API_KEY": (self.aao_api_key, DEMO_AAO_API_KEY),
                "BANK_DEVICE_KEY": (self.device_key, DEMO_DEVICE_KEY),
                "BANK_SERVER_SECRET": (self.server_secret, DEMO_SERVER_SECRET),
            }
            for name, (value, demo) in public.items():
                if value.get_secret_value() == demo:
                    msg = f"{name} must be set outside BANK_ENVIRONMENT=local"
                    raise UnsafeSettingsError(msg)


@lru_cache
def get_settings() -> Settings:
    return Settings()
