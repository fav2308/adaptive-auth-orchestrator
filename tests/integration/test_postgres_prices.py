"""Versioned price catalog against real Postgres (migration 0003)."""

import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.price_catalog_memory import SYNTHETIC_PRICE_FILE, load_price_file
from orchestrator.adapters.price_catalog_postgres import (
    PostgresPriceCatalog,
    PostgresPriceRepository,
)
from orchestrator.domain.pricing import ItemPrice, PriceCatalogError, PriceVersion
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration

SYNTHETIC = load_price_file(SYNTHETIC_PRICE_FILE, "po")


def _bureau(label: str, days: int, cost: str) -> PriceVersion:
    return PriceVersion(
        price_version=label,
        valid_from=SYNTHETIC.valid_from + timedelta(days=days),
        approved_by="po",
        prices=(
            ItemPrice(item="bureau_check", provider="bureau-sim", unit_cost_brl=Decimal(cost)),
        ),
    )


async def test_load_refresh_and_price_by_instant(engine: AsyncEngine) -> None:
    repo = PostgresPriceRepository(engine)
    assert await repo.add(SYNTHETIC, FIXED_NOW)
    assert not await repo.add(SYNTHETIC, FIXED_NOW)  # identical reload is a no-op
    assert await repo.add(_bureau("v2", 30, "0.4000"), FIXED_NOW)

    catalog = PostgresPriceCatalog(repo)
    assert await catalog.refresh() == 2
    now = catalog.price_for("bureau_check", "bureau-sim", FIXED_NOW)
    assert (now.unit_cost_brl, now.price_version) == (Decimal("0.3500"), "synthetic-2026-12")
    later = catalog.price_for("bureau_check", "bureau-sim", FIXED_NOW + timedelta(days=30))
    assert later.price_version == "v2"
    device = catalog.price_for("device_lookup", "device-sim", FIXED_NOW + timedelta(days=30))
    assert device.price_version == "synthetic-2026-12"


@pytest.mark.parametrize(
    "bad",
    [
        _bureau("synthetic-2026-12", 0, "9.0000"),  # same label, different content
        _bureau("v-back", -1, "0.1000"),  # backdated
        _bureau("v-same-start", 0, "0.1000"),  # same start as current
    ],
)
async def test_rule_violations_load_nothing(engine: AsyncEngine, bad: PriceVersion) -> None:
    repo = PostgresPriceRepository(engine)
    await repo.add(SYNTHETIC, FIXED_NOW)
    with pytest.raises(PriceCatalogError):
        await repo.add(bad, FIXED_NOW)
    assert [v.price_version for v in await repo.versions()] == ["synthetic-2026-12"]


async def test_concurrent_loaders_cannot_both_pass(engine: AsyncEngine) -> None:
    repo = PostgresPriceRepository(engine)
    await repo.add(SYNTHETIC, FIXED_NOW)
    results = await asyncio.gather(
        repo.add(_bureau("a", 20, "0.4"), FIXED_NOW),
        repo.add(_bureau("b", 20, "0.5"), FIXED_NOW),
        return_exceptions=True,
    )
    assert sorted(type(r).__name__ for r in results) == ["PriceCatalogError", "bool"]


@pytest.mark.parametrize(
    "statement",
    ["UPDATE price_entry SET unit_cost_brl = 0", "DELETE FROM price_entry", "TRUNCATE price_entry"],
)
async def test_database_enforces_append_only(engine: AsyncEngine, statement: str) -> None:
    await PostgresPriceRepository(engine).add(SYNTHETIC, FIXED_NOW)
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement))


async def test_backdated_reprice_is_refused(engine: AsyncEngine) -> None:
    repo = PostgresPriceRepository(engine)
    await repo.add(SYNTHETIC, SYNTHETIC.valid_from)
    loaded_at = SYNTHETIC.valid_from + timedelta(days=10)
    with pytest.raises(PriceCatalogError, match="already billed"):
        await repo.add(_bureau("back", 5, "0.4000"), loaded_at)
    assert await repo.add(_bureau("ahead", 11, "0.4000"), loaded_at)
    assert [v.price_version for v in await repo.versions()] == [
        SYNTHETIC.price_version,
        "ahead",
    ]
