"""Versioned unit prices, frozen into cost events at write time (ADR-0003).

A :class:`PriceVersion` is a reviewed set of prices that takes effect at ``valid_from``. It can
cover every billable item or only some: an item keeps its previous price until a later version
changes it. Rules (append-only, like every fact in this system):

* A version label is immutable: loading the same version again is a no-op if identical and an
  error if anything differs.
* Prices only move forward: a new price for an item/provider must start after the latest one
  already registered, so the price that applied to a past instant never changes.
* No backdating: a new price for an item/provider that already has one cannot start before
  the moment it is loaded (:func:`check_not_backdated`). Otherwise instants already billed at
  the old price would afterwards resolve to the new one. An item priced for the first time may
  start in the past: nothing could have been billed for it before (no price, no charge).
* Cost events copy the unit cost and the version, so later versions never rewrite history.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from orchestrator.domain.primitives import BRL, FROZEN, Identifier, VersionLabel


class ItemPrice(BaseModel):
    model_config = FROZEN

    item: Identifier
    provider: Identifier
    unit_cost_brl: BRL


class PriceVersion(BaseModel):
    """A set of prices approved together and effective from ``valid_from``."""

    model_config = FROZEN

    price_version: VersionLabel
    valid_from: AwareDatetime
    approved_by: Identifier
    prices: tuple[ItemPrice, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_items(self) -> "PriceVersion":
        keys = [(p.item, p.provider) for p in self.prices]
        if len(keys) != len(set(keys)):
            msg = f"duplicate item/provider in price version {self.price_version}"
            raise ValueError(msg)
        return self

    def same_content(self, other: "PriceVersion") -> bool:
        """Equal prices and start, whoever approved the reload."""
        return (
            self.price_version == other.price_version
            and self.valid_from == other.valid_from
            and set(self.prices) == set(other.prices)
        )


class PriceEntry(BaseModel):
    """Unit price of a billable item at a given provider, as it applies at some instant."""

    model_config = FROZEN

    item: Identifier
    provider: Identifier
    unit_cost_brl: BRL
    price_version: VersionLabel
    valid_from: AwareDatetime


class UnknownPriceError(LookupError):
    """No price applies to an item/provider at that instant. Never bill a guessed price."""


class PriceCatalogError(ValueError):
    """A price version breaks the catalog rules. Nothing is loaded."""


def entries_of(versions: Iterable[PriceVersion]) -> list[PriceEntry]:
    return [
        PriceEntry(
            item=p.item,
            provider=p.provider,
            unit_cost_brl=p.unit_cost_brl,
            price_version=v.price_version,
            valid_from=v.valid_from,
        )
        for v in versions
        for p in v.prices
    ]


def price_at(entries: Iterable[PriceEntry], item: str, provider: str, at: datetime) -> PriceEntry:
    """The entry with the latest ``valid_from`` not after ``at``. Pure."""
    applicable = [
        e for e in entries if e.item == item and e.provider == provider and e.valid_from <= at
    ]
    if not applicable:
        msg = f"no price for item={item!r} provider={provider!r} at {at.isoformat()}"
        raise UnknownPriceError(msg)
    return max(applicable, key=lambda e: e.valid_from)


def check_new_version(existing: Sequence[PriceVersion], new: PriceVersion) -> bool:
    """Validate ``new`` against the loaded versions.

    Returns ``False`` if it is already loaded with identical content (nothing to do), ``True``
    if it must be added. Raises :class:`PriceCatalogError` if it breaks a rule.
    """
    for version in existing:
        if version.price_version == new.price_version:
            if version.same_content(new):
                return False
            msg = f"price version {new.price_version} already exists with different content"
            raise PriceCatalogError(msg)

    latest: dict[tuple[str, str], datetime] = {}
    for entry in entries_of(existing):
        key = (entry.item, entry.provider)
        latest[key] = max(latest.get(key, entry.valid_from), entry.valid_from)
    for price in new.prices:
        current = latest.get((price.item, price.provider))
        if current is not None and new.valid_from <= current:
            msg = (
                f"{price.item}@{price.provider}: valid_from {new.valid_from.isoformat()} must be "
                f"after the current price's start {current.isoformat()} (prices only move forward)"
            )
            raise PriceCatalogError(msg)
    return True


def check_not_backdated(
    existing: Sequence[PriceVersion], new: PriceVersion, loaded_at: datetime
) -> None:
    """Refuse a new version that would change the price of an instant already in the past.

    Applies to items that already have a price; raises :class:`PriceCatalogError`.
    """
    if new.valid_from >= loaded_at:
        return
    priced = {(e.item, e.provider) for e in entries_of(existing) if e.valid_from <= loaded_at}
    repriced = sorted(
        f"{p.item}@{p.provider}" for p in new.prices if (p.item, p.provider) in priced
    )
    if repriced:
        msg = (
            f"price version {new.price_version} starts at {new.valid_from.isoformat()}, before it "
            f"is loaded ({loaded_at.isoformat()}), and would reprice instants already billed: "
            f"{', '.join(repriced)}. Use a valid_from in the future."
        )
        raise PriceCatalogError(msg)
