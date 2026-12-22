"""Map app signals into the event's existing context (ADR-0052 §2, ADR-0023).

``geo.geohash`` becomes the event's ``location`` (the cell center, rounded to 0.1 degree like
any location), and the geohash is dropped. ``network.wifi_hash`` becomes ``network_id`` as
``wifi:<hash>``. So the habitual-context rule of ``rules-v3`` works unchanged. Pure.
"""

from pydantic import BaseModel

from orchestrator.domain.app_signals import (
    WIFI_NETWORK_PREFIX,
    AppSignals,
    ConflictingContextError,
    geohash_center,
)
from orchestrator.domain.events import CoarseLocation
from orchestrator.domain.primitives import FROZEN


class MappedContext(BaseModel):
    """The event's context after the app signals were mapped into it."""

    model_config = FROZEN

    location: CoarseLocation | None
    network_id: str | None
    #: The signals without the geohash, which is dropped once mapped.
    app_signals: AppSignals | None


def map_context(
    signals: AppSignals | None,
    location: CoarseLocation | None,
    network_id: str | None,
) -> MappedContext:
    """Map ``geo.geohash`` to ``location`` and ``network.wifi_hash`` to ``network_id``.

    Raises ``ConflictingContextError`` when the request also sends ``location`` with a
    geohash, or ``network_id`` with a Wi-Fi hash.
    """
    if signals is None:
        return MappedContext(location=location, network_id=network_id, app_signals=None)
    geo, network = signals.geo, signals.network
    if geo is not None and geo.geohash is not None:
        if location is not None:
            msg = "send location or app_signals.geo.geohash, not both"
            raise ConflictingContextError(msg)
        lat, lon = geohash_center(geo.geohash)
        location = CoarseLocation(lat=lat, lon=lon)
        signals = signals.model_copy(update={"geo": geo.model_copy(update={"geohash": None})})
    if network is not None and network.wifi_hash is not None:
        if network_id is not None:
            msg = "send network_id or app_signals.network.wifi_hash, not both"
            raise ConflictingContextError(msg)
        network_id = f"{WIFI_NETWORK_PREFIX}{network.wifi_hash}"
    return MappedContext(location=location, network_id=network_id, app_signals=signals)
