"""Provider SLAs (ADR-0030): catalog, timeouts and the decision budget."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.adapters.sla_catalog_file import (
    SLAS_DIR,
    load_sla_file,
    select_sla,
    shipped_sla_catalogs,
)
from orchestrator.bootstrap import build_runtime, challenge_lock_ttl, resolve_timeouts
from orchestrator.config import Settings
from orchestrator.domain.sla import (
    CreditTier,
    ProviderSla,
    SlaBudgetError,
    SlaCatalog,
    SlaService,
    Timeouts,
    budget_stages,
    check_budget,
    derive_timeouts,
)

SYNTHETIC = load_sla_file(SLAS_DIR / "synthetic-sla-2026-12.toml")
#: Same contracts plus the face bureau, which joined on 2026-12-17 (ADR-0031).
WITH_BUREAU = load_sla_file(SLAS_DIR / "synthetic-sla-2026-12b.toml")


def _sla(**kw: Any) -> ProviderSla:
    fields: dict[str, Any] = {
        "provider": "device-sim",
        "service": SlaService.DEVICE_LOOKUP,
        "availability": Decimal("0.999"),
        "p95_ms": 50,
        "p99_ms": 100,
    }
    return ProviderSla(**{**fields, **kw})


# -- catalog --------------------------------------------------------------------------------
def test_the_synthetic_catalog_covers_every_service() -> None:
    assert SYNTHETIC.sla_version == "synthetic-sla-2026-12"
    assert {p.service for p in SYNTHETIC.providers} == set(SlaService) - {
        SlaService.FACE_BUREAU_MATCH
    }
    assert {p.service for p in WITH_BUREAU.providers} == set(SlaService)
    assert not SYNTHETIC.has_service(SlaService.FACE_BUREAU_MATCH)
    assert WITH_BUREAU.for_service(SlaService.FACE_BUREAU_MATCH).p99_ms == 1200
    assert SYNTHETIC.for_service(SlaService.BUREAU_CHECK).provider == "bureau-sim"
    assert SYNTHETIC.for_provider("otp-sim", "otp_sms") is not None
    assert SYNTHETIC.for_provider("otp-sim", "device_lookup") is None
    assert shipped_sla_catalogs() == (SYNTHETIC, WITH_BUREAU)


def test_a_service_is_required_from_the_day_it_joined() -> None:
    data = WITH_BUREAU.model_dump()
    data["providers"] = [p for p in data["providers"] if p["service"] != "face_bureau_match"]
    with pytest.raises(ValidationError, match="no SLA for face_bureau_match"):
        SlaCatalog.model_validate(data)
    # Before it joined, a catalog without it is complete.
    SlaCatalog.model_validate({**data, "valid_from": datetime(2026, 12, 16, tzinfo=UTC)})


def test_credit_tiers_are_sorted_and_the_deepest_shortfall_wins() -> None:
    sla = _sla(
        credits=(
            CreditTier(availability_below=Decimal("0.95"), credit_rate=Decimal("0.50")),
            CreditTier(availability_below=Decimal("0.999"), credit_rate=Decimal("0.10")),
            CreditTier(availability_below=Decimal("0.99"), credit_rate=Decimal("0.25")),
        )
    )
    assert [t.availability_below for t in sla.credits] == [
        Decimal("0.999"),
        Decimal("0.99"),
        Decimal("0.95"),
    ]
    assert sla.credit_rate(Decimal("0.9995")) == 0
    assert sla.credit_rate(Decimal("0.999")) == 0  # the contract was met exactly
    assert sla.credit_rate(Decimal("0.995")) == Decimal("0.10")
    assert sla.credit_rate(Decimal("0.98")) == Decimal("0.25")
    assert sla.credit_rate(Decimal("0.90")) == Decimal("0.50")
    assert _sla().credit_rate(Decimal("0.5")) == 0  # no credit clause


@pytest.mark.parametrize(
    ("kw", "message"),
    [
        ({"p95_ms": 200}, "p95_ms must not exceed p99_ms"),
        (
            {
                "credits": (
                    CreditTier(availability_below=Decimal("0.9999"), credit_rate=Decimal("0.1")),
                )
            },
            "credits start at or below",
        ),
        (
            {
                "credits": (
                    CreditTier(availability_below=Decimal("0.99"), credit_rate=Decimal("0.3")),
                    CreditTier(availability_below=Decimal("0.95"), credit_rate=Decimal("0.2")),
                )
            },
            "larger credit",
        ),
        (
            {
                "credits": (
                    CreditTier(availability_below=Decimal("0.99"), credit_rate=Decimal("0.1")),
                    CreditTier(availability_below=Decimal("0.99"), credit_rate=Decimal("0.2")),
                )
            },
            "distinct availability thresholds",
        ),
        ({"min_success_rate": Decimal("0.9")}, "min_success_rate"),
        ({"service": SlaService.OTP_SMS}, "min_success_rate"),
    ],
)
def test_invalid_contracts(kw: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        _sla(**kw)


def test_a_catalog_needs_one_contract_per_service() -> None:
    providers = list(SYNTHETIC.providers)
    with pytest.raises(ValidationError, match="one SLA per service"):
        SYNTHETIC.model_copy(update={}).model_validate(
            {**SYNTHETIC.model_dump(), "providers": [*providers, providers[0]]}
        )
    with pytest.raises(ValidationError, match="no SLA for device_lookup"):
        SlaCatalog.model_validate({**SYNTHETIC.model_dump(), "providers": providers[1:]})


def test_selecting_a_catalog(tmp_path: Path) -> None:
    later = SYNTHETIC.model_copy(
        update={"sla_version": "sla-2027-01", "valid_from": datetime(2027, 1, 1, tzinfo=UTC)}
    )
    catalogs = (SYNTHETIC, later)
    assert select_sla(catalogs) == later
    assert select_sla(catalogs, at=datetime(2026, 12, 20, tzinfo=UTC)) == SYNTHETIC
    assert select_sla(catalogs, version="synthetic-sla-2026-12") == SYNTHETIC
    with pytest.raises(ValueError, match="unknown SLA version 'nope'"):
        select_sla(catalogs, version="nope")
    with pytest.raises(ValueError, match="no SLA catalog valid at"):
        select_sla(catalogs, at=datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(ValueError, match="no SLA catalog in"):
        shipped_sla_catalogs(tmp_path)
    source = (SLAS_DIR / "synthetic-sla-2026-12.toml").read_text()
    (tmp_path / "a.toml").write_text(source)
    (tmp_path / "b.toml").write_text(source)
    with pytest.raises(ValueError, match="duplicate SLA versions"):
        shipped_sla_catalogs(tmp_path)


# -- timeouts and budget --------------------------------------------------------------------
def test_timeouts_are_the_contracted_p99() -> None:
    base = {"device_ms": 100, "bureau_ms": 120, "sim_check_ms": 60, "face_enrollment_ms": 40}
    # Before the bureau joined, its call waits as long as a factor.
    assert derive_timeouts(SYNTHETIC) == Timeouts(**base, factor_ms=2000, face_bureau_ms=2000)
    assert derive_timeouts(WITH_BUREAU) == Timeouts(**base, factor_ms=2000, face_bureau_ms=1200)


def test_the_defaults_fit_the_300_ms_budget_exactly() -> None:
    stages = budget_stages(
        derive_timeouts(SYNTHETIC), feature_ms=20, pix_volume_ms=20, shadow_ms=50, reserve_ms=10
    )
    assert stages == {
        "enrichment": 120,
        "pix_volume": 20,
        "sim_check": 60,
        "face_enrollment": 40,
        "shadow": 50,
        "reserve": 10,
    }
    check_budget(stages, 300)
    with pytest.raises(SlaBudgetError, match=r"up to 300 ms .* over the 299 ms budget"):
        check_budget(stages, 299)


def test_resolve_timeouts_from_settings() -> None:
    assert resolve_timeouts(Settings()) == derive_timeouts(WITH_BUREAU)
    pinned = Settings(sla_version="synthetic-sla-2026-12")
    assert resolve_timeouts(pinned) == derive_timeouts(SYNTHETIC)
    overridden = resolve_timeouts(
        Settings(
            provider_timeout_ms=90,
            sim_check_timeout_ms=50,
            factor_timeout_ms=3000,
            face_bureau_timeout_ms=900,
        )
    )
    assert overridden.face_bureau_ms == 900
    assert (overridden.device_ms, overridden.bureau_ms) == (90, 90)
    assert (overridden.sim_check_ms, overridden.factor_ms) == (50, 3000)
    assert challenge_lock_ttl(overridden).total_seconds() == 30
    with pytest.raises(ValueError, match="unknown SLA version"):
        resolve_timeouts(Settings(sla_version="nope"))


def test_the_process_refuses_to_start_over_budget() -> None:
    with pytest.raises(SlaBudgetError, match="over the 300 ms budget"):
        build_runtime(Settings(provider_timeout_ms=200))
    with pytest.raises(SlaBudgetError):
        build_runtime(Settings(shadow_timeout_ms=60))
    # A larger budget (or a shorter stage) makes room.
    runtime = build_runtime(Settings(provider_timeout_ms=200, decision_timeout_ms=400))
    assert runtime.decisions.enricher.device_timeout_ms == 200
    assert runtime.challenges.timeout_ms == 2000


def test_the_feature_read_counts_only_when_scorer_v2_runs() -> None:
    with pytest.raises(SlaBudgetError):
        resolve_timeouts(Settings(shadow_scoring=True, feature_timeout_ms=130))
    resolve_timeouts(Settings(feature_timeout_ms=130))
