import asyncio
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from orchestrator.adapters.price_catalog_memory import (
    SYNTHETIC_PRICE_VERSION,
    InMemoryPriceCatalog,
    load_price_file,
    synthetic_price_catalog,
)
from orchestrator.adapters.price_catalog_postgres import (
    PostgresPriceCatalog,
    PostgresPriceRepository,
)
from orchestrator.domain.enums import FactorType
from orchestrator.domain.pricing import ItemPrice, PriceVersion, UnknownPriceError
from orchestrator.ports.price_catalog import PriceCatalog
from tests.factories import FIXED_NOW


def test_synthetic_catalog_prices_everything() -> None:
    catalog: PriceCatalog = synthetic_price_catalog()
    entry = catalog.price_for("device_lookup", "device-sim", FIXED_NOW)
    assert entry.unit_cost_brl == Decimal("0.0800")
    assert entry.price_version == SYNTHETIC_PRICE_VERSION
    version, llm, sim, bureau = synthetic_price_catalog().versions
    # Every factor is priced; the bureau selfie in its own version, from the day it joined.
    assert {p.item for p in version.prices} >= {f.value for f in FactorType} - {"face_bureau_match"}
    assert version.approved_by == "repository"
    # LLM prices are their own version, per model (ADR-0018).
    assert llm.price_version == "synthetic-llm-2026-12"
    # The carrier SIM check too, so synthetic-2026-12 stays immutable (ADR-0026).
    assert sim.price_version == "synthetic-sim-2026-12"
    # And the face bureau (ADR-0031), from the day it joined.
    assert bureau.price_version == "synthetic-bureau-2026-12"
    assert {p.item for p in bureau.prices} == {FactorType.FACE_BUREAU.value}
    assert catalog.price_for(
        "face_bureau_match", "face-bureau-sim", FIXED_NOW + timedelta(days=2)
    ).unit_cost_brl == Decimal("0.9000")
    assert catalog.price_for("sim_swap_check", "sim-swap-sim", FIXED_NOW).unit_cost_brl == (
        Decimal("0.0400")
    )
    assert catalog.price_for("llm_output_mtok", "claude-opus-5-5", FIXED_NOW).unit_cost_brl == (
        Decimal("110.0000")
    )


def test_synthetic_catalog_has_no_price_before_it_starts() -> None:
    with pytest.raises(UnknownPriceError):
        synthetic_price_catalog().price_for(
            "device_lookup", "device-sim", FIXED_NOW - timedelta(days=30)
        )


def test_add_reports_noop_for_identical_reload() -> None:
    catalog = synthetic_price_catalog()
    assert not catalog.add(catalog.versions[0])


def test_price_file_reads_numbers_as_decimal_and_validates(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        'price_version = "x"\nvalid_from = 2026-12-01T00:00:00Z\n'
        '[[prices]]\nitem = "a"\nprovider = "b"\nunit_cost_brl = 0.1\n'
    )
    # parse_float=Decimal keeps it exact, so 0.1 is accepted as Decimal("0.1") ...
    assert load_price_file(path, "po").prices[0].unit_cost_brl == Decimal("0.1")
    path.write_text('price_version = "x"\nvalid_from = 2026-12-01\n[[prices]]\nitem = "a"\n')
    with pytest.raises(ValidationError):  # ... while a naive date or missing fields fail
        load_price_file(path, "po")


class _FakeRepository:
    def __init__(self) -> None:
        self.loaded: list[PriceVersion] = []
        self.calls = 0
        self.fail = False

    async def versions(self) -> list[PriceVersion]:
        self.calls += 1
        if self.fail:
            raise ConnectionError("db down")
        return list(self.loaded)


async def test_postgres_catalog_serves_snapshot_and_survives_failed_refresh() -> None:
    repo = _FakeRepository()
    catalog = PostgresPriceCatalog(repo)  # type: ignore[arg-type]
    assert await catalog.refresh() == 0
    with pytest.raises(UnknownPriceError):
        catalog.price_for("a", "s", FIXED_NOW)

    repo.loaded = [
        PriceVersion(
            price_version="v1",
            valid_from=FIXED_NOW,
            approved_by="po",
            prices=(ItemPrice(item="a", provider="s", unit_cost_brl=Decimal("0.5")),),
        )
    ]
    repo.fail = True
    task = asyncio.create_task(catalog.refresh_forever(0.001))
    await asyncio.sleep(0.02)
    repo.fail = False
    await asyncio.sleep(0.02)
    task.cancel()
    assert catalog.price_for("a", "s", FIXED_NOW).unit_cost_brl == Decimal("0.5")
    assert repo.calls > 2


def test_repository_type_is_exported() -> None:
    assert PostgresPriceRepository.__name__ == "PostgresPriceRepository"
    assert InMemoryPriceCatalog().versions == ()
