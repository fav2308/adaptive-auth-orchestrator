"""App signals ``app-signals-v1``: derived device signals sent by a bank app (ADR-0052 §2).

Every field is derived on the phone. Raw coordinates, an SSID or BSSID, IP addresses,
keystrokes, typed content and touch coordinates never reach the orchestrator: every level
is ``extra="forbid"``, so a field such as ``lat``, ``ssid`` or ``keys`` is rejected.

Pure: validation, the geohash decoding, the freshness check and the audit marker. No I/O.
The mapping into the event's ``location`` and ``network_id`` is in ``app_context``.

A missing signal (permission denied, offline, turned off by the customer) is ``null``, which
means unknown; it never fails a request (ADR-0052 §5).
"""

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    JsonValue,
    StrictBool,
    StringConstraints,
    model_validator,
)

from orchestrator.domain.errors import DomainError
from orchestrator.domain.primitives import FROZEN

SCHEMA_VERSION = "app-signals-v1"

#: ``collected_at`` may be at most this old, against the event time and the decision clock.
MAX_AGE = timedelta(minutes=5)
#: How far ``collected_at`` may run ahead of the event time or the decision clock (phone and
#: server clocks drift). Anything later is rejected.
MAX_CLOCK_SKEW = timedelta(seconds=30)

#: Geohash alphabet (base32 without a, i, l, o).
GEOHASH_ALPHABET = "0123456789bcdefghjkmnpqrstuvwxyz"
GEOHASH_LENGTH = 5
#: Prefix of the ``network_id`` built from a Wi-Fi hash.
WIFI_NETWORK_PREFIX = "wifi:"


def _int(low: int, high: int) -> object:
    return Field(strict=True, ge=low, le=high)


Geohash = Annotated[str, StringConstraints(pattern=rf"^[{GEOHASH_ALPHABET}]{{{GEOHASH_LENGTH}}}$")]
#: First 16 hex characters of HMAC-SHA256(install salt, SSID), computed on the phone.
WifiHash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
#: ``MAJOR.MINOR.PATCH`` of the app manifest; nothing else (no free text).
SemVer = Annotated[
    str,
    StringConstraints(pattern=r"^(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$"),
]


class SignalSource(StrEnum):
    #: Measured by the phone's sensors.
    DEVICE = "device"
    #: Set by the app's demo panel: SYNTHETIC, never learned from (ADR-0052 §3).
    SCENARIO = "scenario"


class DemoScenario(StrEnum):
    """Demo panel scenarios (ADR-0052 §3)."""

    TRAVEL = "travel"
    NEW_WIFI = "new_wifi"
    SIM_SWAP = "sim_swap"
    PIX_BURST = "pix_burst"
    NEW_DEVICE = "new_device"


class TypedField(StrEnum):
    PASSWORD = "password"  # noqa: S105 - name of the measured input, not a secret
    PIX_AMOUNT = "pix_amount"


class GeoPermission(StrEnum):
    GRANTED = "granted"
    DENIED = "denied"
    UNAVAILABLE = "unavailable"


class NetworkKind(StrEnum):
    WIFI = "wifi"
    CELLULAR = "cellular"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


class Platform(StrEnum):
    IOS = "ios"
    ANDROID = "android"


class TypingSignals(BaseModel):
    """Typing cadence of one input, from the times its length changed (never what changed).

    Behavioral biometrics (LGPD art. 11): the means never reach the audit trail or the lake.
    """

    model_config = FROZEN

    #: Which input was measured.
    field: TypedField
    #: Number of intervals between text changes.
    sample_size: Annotated[int, _int(2, 256)]
    #: Mean and standard deviation of those intervals, in milliseconds.
    interval_mean_ms: Annotated[int, _int(0, 5000)]
    interval_stdev_ms: Annotated[int, _int(0, 5000)]
    #: A change added more than one character at once.
    pasted: StrictBool


class TouchSignals(BaseModel):
    """Taps on the screen of the flow: a count and the intervals between them, no coordinates."""

    model_config = FROZEN

    tap_count: Annotated[int, _int(0, 1000)]
    interval_mean_ms: Annotated[int, _int(0, 10000)]
    interval_stdev_ms: Annotated[int, _int(0, 10000)]


class GeoSignals(BaseModel):
    """A 5-character geohash (about 4.9 x 4.9 km) encoded on the phone, never coordinates."""

    model_config = FROZEN

    #: ``null`` when there is no fix (permission denied, unavailable, or no fix in time).
    geohash: Geohash | None = None
    #: The OS location permission (when in use only).
    permission: GeoPermission

    @model_validator(mode="after")
    def _fix_needs_permission(self) -> "GeoSignals":
        if self.geohash is not None and self.permission is not GeoPermission.GRANTED:
            msg = "geohash is only allowed when permission is granted"
            raise ValueError(msg)
        return self


class NetworkSignals(BaseModel):
    """The kind of network and, on Wi-Fi, a salted hash of the SSID (never the SSID itself)."""

    model_config = FROZEN

    kind: NetworkKind
    #: Only when ``kind`` is ``wifi``; often ``null`` on iOS (no SSID in Expo Go).
    wifi_hash: WifiHash | None = None

    @model_validator(mode="after")
    def _hash_only_on_wifi(self) -> "NetworkSignals":
        if self.wifi_hash is not None and self.kind is not NetworkKind.WIFI:
            msg = "wifi_hash is only allowed when kind is wifi"
            raise ValueError(msg)
        return self


class DeviceAppSignals(BaseModel):
    """What the app reports about the phone. Self-reported: it never replaces the device
    provider's signals (ADR-0052 §2)."""

    model_config = FROZEN

    platform: Platform
    os_major: Annotated[int, _int(7, 99)]
    #: ``false`` means an emulator; ``null`` when unknown.
    physical: StrictBool | None = None
    #: Root check, Android only; always ``null`` on iOS.
    rooted: StrictBool | None = None
    app_version: SemVer

    @model_validator(mode="after")
    def _root_check_android_only(self) -> "DeviceAppSignals":
        if self.rooted is not None and self.platform is Platform.IOS:
            msg = "rooted is only allowed on android"
            raise ValueError(msg)
        return self


class AppSignals(BaseModel):
    """The ``app_signals`` object of a decision request (``app-signals-v1``)."""

    model_config = FROZEN

    schema_version: Literal["app-signals-v1"]
    #: ``scenario`` when the app's demo panel is on.
    source: SignalSource
    #: Required when ``source`` is ``scenario``, absent otherwise.
    scenario: DemoScenario | None = None
    #: When the phone collected the signals (phone clock); at most ``MAX_AGE`` old.
    collected_at: AwareDatetime
    typing: TypingSignals | None = None
    touch: TouchSignals | None = None
    geo: GeoSignals | None = None
    network: NetworkSignals | None = None
    device: DeviceAppSignals | None = None

    @model_validator(mode="after")
    def _scenario_iff_demo(self) -> "AppSignals":
        if (self.source is SignalSource.SCENARIO) != (self.scenario is not None):
            msg = "scenario is required when source is scenario, and only then"
            raise ValueError(msg)
        return self

    @property
    def is_scenario(self) -> bool:
        return self.source is SignalSource.SCENARIO


class InvalidAppSignalsError(DomainError):
    """``app_signals`` break the contract. The message never carries a submitted value."""

    code = "INVALID_APP_SIGNALS"


class ConflictingContextError(DomainError):
    """The request sends a context both directly and through ``app_signals``."""

    code = "CONFLICTING_CONTEXT"


def geohash_center(geohash: str) -> tuple[float, float]:
    """Latitude and longitude of the center of a geohash cell."""
    lat_low, lat_high, lon_low, lon_high = -90.0, 90.0, -180.0, 180.0
    even = True  # bits alternate, longitude first
    for char in geohash:
        index = GEOHASH_ALPHABET.find(char)
        if index < 0:
            msg = "geohash has a character outside the base32 alphabet"
            raise InvalidAppSignalsError(msg)
        for shift in range(4, -1, -1):
            bit = (index >> shift) & 1
            if even:
                middle = (lon_low + lon_high) / 2
                lon_low, lon_high = (middle, lon_high) if bit else (lon_low, middle)
            else:
                middle = (lat_low + lat_high) / 2
                lat_low, lat_high = (middle, lat_high) if bit else (lat_low, middle)
            even = not even
    return (lat_low + lat_high) / 2, (lon_low + lon_high) / 2


def check_freshness(signals: AppSignals, event_time: datetime, now: datetime) -> None:
    """``collected_at`` must be at most ``MAX_AGE`` before both the event time and the decision
    clock, and at most ``MAX_CLOCK_SKEW`` after either. Raises ``InvalidAppSignalsError``."""
    collected = signals.collected_at
    for name, reference in (("the event timestamp", event_time), ("the server clock", now)):
        if collected < reference - MAX_AGE:
            msg = f"app_signals.collected_at is more than 5 minutes before {name}"
            raise InvalidAppSignalsError(msg)
        if collected > reference + MAX_CLOCK_SKEW:
            msg = f"app_signals.collected_at is later than {name}"
            raise InvalidAppSignalsError(msg)


#: Sections of ``app-signals-v1`` named in the audit marker's ``sections`` map (5.8b); the
#: marker calls ``geo`` "location". Each is ``"present"`` when the app sent it, else ``null``.
MARKER_SECTIONS: tuple[str, ...] = ("device", "location", "network", "typing", "touch")
SECTION_PRESENT = "present"


def marker_sections(signals: AppSignals) -> dict[str, JsonValue]:
    """Which sections the app sent and two states, never a value (ADR-0052 §3, 5.8b).

    ``location_permission`` is the OS permission of the location section and ``network_kind``
    the network section's kind; both ``null`` when the section was not sent. No geohash, Wi-Fi
    hash, count, mean, standard deviation, sample size, OS or app version.
    """
    sent = {
        "device": signals.device,
        "location": signals.geo,
        "network": signals.network,
        "typing": signals.typing,
        "touch": signals.touch,
    }
    sections: dict[str, JsonValue] = {
        name: SECTION_PRESENT if sent[name] is not None else None for name in MARKER_SECTIONS
    }
    sections["location_permission"] = signals.geo.permission.value if signals.geo else None
    sections["network_kind"] = signals.network.kind.value if signals.network else None
    return sections


def audit_marker(signals: AppSignals) -> dict[str, JsonValue]:
    """What the decision's audit entry keeps of the app signals (ADR-0052 §3, §7).

    The schema, the scenario marker and, since 5.8b, ``sections`` (``marker_sections``): no
    cadence, no geohash, no Wi-Fi hash (the 0.1 degree cell and ``network_id`` are already in
    the event). Rule results come with the shadow scorer (``rules-v4``) in their own section.
    Rows written before 5.8b have no ``sections``; they are never rewritten.
    """
    return {
        "schema_version": signals.schema_version,
        "source": signals.source.value,
        "scenario": signals.scenario.value if signals.scenario else None,
        "sections": marker_sections(signals),
    }


def marker_source(marker: object) -> SignalSource | None:
    """The ``source`` of a decision's audit marker; ``None``: no app signals or unreadable."""
    if not isinstance(marker, dict):
        return None
    source = marker.get("source")
    try:
        return SignalSource(source) if isinstance(source, str) else None
    except ValueError:
        return None


def marker_scenario(marker: object) -> str | None:
    """The demo scenario id of a decision's audit marker; ``None`` for a real event."""
    if marker_source(marker) is not SignalSource.SCENARIO:
        return None
    scenario = marker.get("scenario") if isinstance(marker, dict) else None
    return scenario if isinstance(scenario, str) and scenario else None
