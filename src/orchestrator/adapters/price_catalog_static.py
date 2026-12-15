"""Static price catalog with SYNTHETIC prices (placeholders, not real contracts)."""

from collections.abc import Iterable
from decimal import Decimal

from orchestrator.domain.enums import FactorType
from orchestrator.domain.pricing import PriceEntry, UnknownPriceError


class StaticPriceCatalog:
    def __init__(self, entries: Iterable[PriceEntry]) -> None:
        self._entries: dict[tuple[str, str], PriceEntry] = {}
        for entry in entries:
            key = (entry.item, entry.provider)
            if key in self._entries:
                msg = f"duplicate price for item={entry.item!r} provider={entry.provider!r}"
                raise ValueError(msg)
            self._entries[key] = entry

    def price_for(self, item: str, provider: str) -> PriceEntry:
        try:
            return self._entries[(item, provider)]
        except KeyError:
            msg = f"no price for item={item!r} provider={provider!r}"
            raise UnknownPriceError(msg) from None


SYNTHETIC_PRICE_VERSION = "synthetic-2026-12"

_SYNTHETIC_PRICES: tuple[tuple[str, str, str], ...] = (
    # (item, provider, unit_cost_brl)
    ("device_lookup", "device-sim", "0.0800"),
    ("bureau_check", "bureau-sim", "0.3500"),
    (FactorType.PASSIVE, "orchestrator", "0.0000"),
    (FactorType.TRANSACTIONAL_PASSWORD, "orchestrator", "0.0000"),
    (FactorType.OTP_SMS, "otp-sim", "0.0900"),
    (FactorType.OTP_WHATSAPP, "otp-sim", "0.0500"),
    (FactorType.FACE_BIOMETRICS, "biometrics-sim", "0.6000"),
)

SYNTHETIC_PRICES: tuple[PriceEntry, ...] = tuple(
    PriceEntry(
        item=item,
        provider=provider,
        unit_cost_brl=Decimal(cost),
        price_version=SYNTHETIC_PRICE_VERSION,
    )
    for item, provider, cost in _SYNTHETIC_PRICES
)


def synthetic_price_catalog() -> StaticPriceCatalog:
    return StaticPriceCatalog(SYNTHETIC_PRICES)
