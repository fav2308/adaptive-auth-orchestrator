"""The bank's own validation of ``app_signals`` (``app-signals-v1``, ADR-0052 §2).

The bank checks the object before forwarding it unchanged to the orchestrator. It never
logs or stores it. This is an independent copy of the contract (the bank never imports the
orchestrator); ``tests/contract`` checks it against a snapshot of the orchestrator's OpenAPI.

Every level is ``extra="forbid"``: a raw coordinate, an SSID or keystrokes (``lat``,
``ssid``, ``keys``) are refused with ``422 INVALID_APP_SIGNALS``, without echoing values.
"""

import copy
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ModelWrapValidatorHandler,
    PrivateAttr,
    StrictBool,
    StringConstraints,
    model_validator,
)

SCHEMA_VERSION = "app-signals-v1"
MAX_AGE = timedelta(minutes=5)
MAX_CLOCK_SKEW = timedelta(seconds=30)
GEOHASH_ALPHABET = "0123456789bcdefghjkmnpqrstuvwxyz"

_STRICT = ConfigDict(frozen=True, extra="forbid")


def _int(low: int, high: int) -> Any:
    return Field(strict=True, ge=low, le=high)


Geohash = Annotated[str, StringConstraints(pattern=rf"^[{GEOHASH_ALPHABET}]{{5}}$")]
WifiHash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
SemVer = Annotated[
    str,
    StringConstraints(pattern=r"^(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$"),
]


class SignalSource(StrEnum):
    DEVICE = "device"
    SCENARIO = "scenario"


class DemoScenario(StrEnum):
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
    """Cadence of one input, from the times its length changed (never what changed)."""

    model_config = _STRICT

    field: TypedField = Field(description="Which input was measured.")
    sample_size: Annotated[int, _int(2, 256)] = Field(
        description="Number of intervals between text changes."
    )
    interval_mean_ms: Annotated[int, _int(0, 5000)] = Field(description="Mean interval, ms.")
    interval_stdev_ms: Annotated[int, _int(0, 5000)] = Field(description="Their stdev, ms.")
    pasted: StrictBool = Field(description="A change added more than one character at once.")


class TouchSignals(BaseModel):
    """Taps on the flow's screens: a count and intervals, never coordinates."""

    model_config = _STRICT

    tap_count: Annotated[int, _int(0, 1000)]
    interval_mean_ms: Annotated[int, _int(0, 10000)]
    interval_stdev_ms: Annotated[int, _int(0, 10000)]


class GeoSignals(BaseModel):
    """A 5-character geohash (about 4.9 x 4.9 km) encoded on the phone, never coordinates."""

    model_config = _STRICT

    geohash: Geohash | None = None
    permission: GeoPermission

    @model_validator(mode="after")
    def _fix_needs_permission(self) -> "GeoSignals":
        if self.geohash is not None and self.permission is not GeoPermission.GRANTED:
            msg = "geohash is only allowed when permission is granted"
            raise ValueError(msg)
        return self


class NetworkSignals(BaseModel):
    """The network kind and, on Wi-Fi, a salted hash of the SSID (never the SSID)."""

    model_config = _STRICT

    kind: NetworkKind
    wifi_hash: WifiHash | None = None

    @model_validator(mode="after")
    def _hash_only_on_wifi(self) -> "NetworkSignals":
        if self.wifi_hash is not None and self.kind is not NetworkKind.WIFI:
            msg = "wifi_hash is only allowed when kind is wifi"
            raise ValueError(msg)
        return self


class DeviceAppSignals(BaseModel):
    """What the app reports about the phone (self-reported)."""

    model_config = _STRICT

    platform: Platform
    os_major: Annotated[int, _int(7, 99)]
    physical: StrictBool | None = None
    rooted: StrictBool | None = None
    app_version: SemVer

    @model_validator(mode="after")
    def _root_check_android_only(self) -> "DeviceAppSignals":
        if self.rooted is not None and self.platform is Platform.IOS:
            msg = "rooted is only allowed on android"
            raise ValueError(msg)
        return self


class AppSignals(BaseModel):
    """``app_signals`` as the app sends it to the bank and the bank forwards it."""

    model_config = _STRICT

    schema_version: Literal["app-signals-v1"]
    source: SignalSource
    scenario: DemoScenario | None = None
    collected_at: AwareDatetime
    typing: TypingSignals | None = None
    touch: TouchSignals | None = None
    geo: GeoSignals | None = None
    network: NetworkSignals | None = None
    device: DeviceAppSignals | None = None
    #: The JSON object as received, kept to forward it unchanged once validated.
    _received: dict[str, Any] | None = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def _keep_received(
        cls, data: Any, handler: ModelWrapValidatorHandler["AppSignals"]
    ) -> "AppSignals":
        signals = handler(data)
        if isinstance(data, dict):
            signals._received = copy.deepcopy(data)
        return signals

    @model_validator(mode="after")
    def _scenario_iff_demo(self) -> "AppSignals":
        if (self.source is SignalSource.SCENARIO) != (self.scenario is not None):
            msg = "scenario is required when source is scenario, and only then"
            raise ValueError(msg)
        return self

    @property
    def is_scenario(self) -> bool:
        return self.source is SignalSource.SCENARIO

    def forwarded(self) -> dict[str, Any]:
        """The object exactly as the app sent it, for the orchestrator. Safe to forward: the
        whole object passed validation, so it holds only the contract's fields."""
        if self._received is not None:
            return copy.deepcopy(self._received)
        return self.model_dump(mode="json", exclude_unset=True)


class InvalidAppSignalsError(ValueError):
    """The signals break the contract or the bank's guards. Never carries a value."""


def check_app_signals(signals: AppSignals | None, *, now: datetime, demo: bool) -> None:
    """The bank's guards on top of the schema; raises ``InvalidAppSignalsError``.

    - ``source=scenario`` only when the bank runs with demo enabled (ADR-0052 §3, 5.2b M1);
    - ``collected_at`` at most 5 minutes old and at most 30 s ahead of the bank's clock.
    """
    if signals is None:
        return
    if signals.is_scenario and not demo:
        msg = "app_signals.source=scenario is only accepted when the bank runs in demo mode"
        raise InvalidAppSignalsError(msg)
    if signals.collected_at < now - MAX_AGE:
        msg = "app_signals.collected_at is more than 5 minutes old"
        raise InvalidAppSignalsError(msg)
    if signals.collected_at > now + MAX_CLOCK_SKEW:
        msg = "app_signals.collected_at is in the future"
        raise InvalidAppSignalsError(msg)
