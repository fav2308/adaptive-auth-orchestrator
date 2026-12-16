from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.domain.pricing import (
    ItemPrice,
    PriceCatalogError,
    PriceVersion,
    UnknownPriceError,
    check_new_version,
    check_not_backdated,
    entries_of,
    price_at,
)
from tests.factories import FIXED_NOW

DAY = timedelta(days=1)


def _version(label: str, start: Any, **prices: str) -> PriceVersion:
    return PriceVersion(
        price_version=label,
        valid_from=start,
        approved_by="po",
        prices=tuple(
            ItemPrice(item=item, provider="sim", unit_cost_brl=Decimal(cost))
            for item, cost in prices.items()
        ),
    )


V1 = _version("v1", FIXED_NOW - 10 * DAY, bureau="0.3500", device="0.0800")
V2 = _version("v2", FIXED_NOW + DAY, bureau="0.4000")  # partial: only bureau changes


def test_price_applies_from_its_start_and_partial_versions_keep_others() -> None:
    entries = entries_of([V1, V2])
    now = price_at(entries, "bureau", "sim", FIXED_NOW)
    assert (now.unit_cost_brl, now.price_version) == (Decimal("0.3500"), "v1")
    later = price_at(entries, "bureau", "sim", FIXED_NOW + DAY)
    assert (later.unit_cost_brl, later.price_version) == (Decimal("0.4000"), "v2")
    assert price_at(entries, "device", "sim", FIXED_NOW + 2 * DAY).price_version == "v1"


@pytest.mark.parametrize(
    ("item", "at"),
    [("bureau", FIXED_NOW - 11 * DAY), ("unknown", FIXED_NOW)],
)
def test_no_applicable_price_raises(item: str, at: Any) -> None:
    with pytest.raises(UnknownPriceError):
        price_at(entries_of([V1]), item, "sim", at)


def test_new_version_is_accepted_and_identical_reload_is_a_noop() -> None:
    assert check_new_version([V1], V2)
    reloaded = V1.model_copy(update={"approved_by": "someone-else"})
    assert not check_new_version([V1, V2], reloaded)


def test_version_label_is_immutable() -> None:
    changed = _version("v1", V1.valid_from, bureau="0.9999", device="0.0800")
    with pytest.raises(PriceCatalogError, match="different content"):
        check_new_version([V1], changed)


@pytest.mark.parametrize("start", [FIXED_NOW - 10 * DAY, FIXED_NOW - 20 * DAY])
def test_prices_only_move_forward(start: Any) -> None:
    with pytest.raises(PriceCatalogError, match="only move forward"):
        check_new_version([V1], _version("v0", start, bureau="0.1000"))


def test_new_item_can_start_any_time() -> None:
    assert check_new_version([V1], _version("v3", FIXED_NOW - 30 * DAY, otp="0.0500"))


@pytest.mark.parametrize(
    "prices",
    [
        (),
        (
            ItemPrice(item="a", provider="s", unit_cost_brl=Decimal(1)),
            ItemPrice(item="a", provider="s", unit_cost_brl=Decimal(2)),
        ),
    ],
)
def test_invalid_versions(prices: tuple[ItemPrice, ...]) -> None:
    with pytest.raises(ValidationError):
        PriceVersion(price_version="v", valid_from=FIXED_NOW, approved_by="po", prices=prices)


def test_float_price_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ItemPrice(item="a", provider="s", unit_cost_brl=0.1)


def test_future_version_and_first_price_of_an_item_may_be_loaded() -> None:
    check_not_backdated([V1], V2, FIXED_NOW)  # starts tomorrow
    check_not_backdated([V1], _version("v3", FIXED_NOW - 30 * DAY, otp="0.05"), FIXED_NOW)
    check_not_backdated([], V1, FIXED_NOW)  # a fresh catalog may start in the past


def test_backdated_reprice_of_a_billed_item_is_refused() -> None:
    backdated = _version("v2", FIXED_NOW - DAY, bureau="0.4000", otp="0.0500")
    with pytest.raises(PriceCatalogError, match="reprice instants already billed: bureau@sim"):
        check_not_backdated([V1], backdated, FIXED_NOW)
