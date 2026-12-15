from decimal import Decimal

import pytest

from orchestrator.adapters.price_catalog_static import (
    SYNTHETIC_PRICE_VERSION,
    SYNTHETIC_PRICES,
    StaticPriceCatalog,
    synthetic_price_catalog,
)
from orchestrator.domain.enums import FactorType
from orchestrator.domain.pricing import UnknownPriceError
from orchestrator.ports.price_catalog import PriceCatalog


def test_returns_price_with_version() -> None:
    catalog: PriceCatalog = synthetic_price_catalog()
    entry = catalog.price_for("device_lookup", "device-sim")
    assert entry.unit_cost_brl == Decimal("0.08")
    assert entry.price_version == SYNTHETIC_PRICE_VERSION


def test_every_factor_has_a_price() -> None:
    priced = {e.item for e in SYNTHETIC_PRICES}
    assert {f.value for f in FactorType} <= priced


def test_unknown_price_raises() -> None:
    with pytest.raises(UnknownPriceError):
        synthetic_price_catalog().price_for("device_lookup", "other-vendor")


def test_rejects_duplicates() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        StaticPriceCatalog([SYNTHETIC_PRICES[0], SYNTHETIC_PRICES[0]])
