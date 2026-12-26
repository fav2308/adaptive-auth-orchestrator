"""``app-signals-v1`` (ADR-0052 §2): ranges, forbidden fields, mapping, freshness, marker.

SYNTHETIC values only: made-up geohashes and Wi-Fi hashes, no real place or network.
"""

import json
from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.domain.app_context import map_context
from orchestrator.domain.app_signals import (
    GEOHASH_ALPHABET,
    MARKER_SECTIONS,
    MAX_AGE,
    MAX_CLOCK_SKEW,
    AppSignals,
    ConflictingContextError,
    DemoScenario,
    GeoPermission,
    InvalidAppSignalsError,
    NetworkKind,
    SignalSource,
    audit_marker,
    check_freshness,
    geohash_center,
    marker_scenario,
    marker_sections,
    marker_source,
)
from orchestrator.domain.events import CoarseLocation
from tests.factories import FIXED_NOW, make_event

#: SYNTHETIC: a 5-character cell and a made-up Wi-Fi hash.
GEOHASH = "6gyf4"
WIFI_HASH = "0123456789abcdef"


def signals(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "app-signals-v1",
        "source": "device",
        "collected_at": FIXED_NOW.isoformat(),
        "typing": {
            "field": "password",
            "sample_size": 8,
            "interval_mean_ms": 180,
            "interval_stdev_ms": 40,
            "pasted": False,
        },
        "touch": {"tap_count": 12, "interval_mean_ms": 600, "interval_stdev_ms": 200},
        "geo": {"geohash": GEOHASH, "permission": "granted"},
        "network": {"kind": "wifi", "wifi_hash": WIFI_HASH},
        "device": {
            "platform": "android",
            "os_major": 14,
            "physical": True,
            "rooted": False,
            "app_version": "1.0.0",
        },
    }
    data.update(overrides)
    return data


def with_section(section: str, **fields: Any) -> dict[str, Any]:
    base = signals()
    return signals(**{section: {**base[section], **fields}})


def parse(data: dict[str, Any]) -> AppSignals:
    return AppSignals.model_validate(data)


def test_a_full_device_payload_is_valid() -> None:
    parsed = parse(signals())
    assert parsed.source == "device"
    assert parsed.scenario is None
    assert not parsed.is_scenario


def test_every_section_may_be_missing_or_null() -> None:
    minimal = {
        "schema_version": "app-signals-v1",
        "source": "device",
        "collected_at": FIXED_NOW.isoformat(),
    }
    parsed = parse(minimal)
    assert (parsed.typing, parsed.touch, parsed.geo, parsed.network, parsed.device) == (
        None,
        None,
        None,
        None,
        None,
    )
    nulls = {**minimal, **dict.fromkeys(("typing", "touch", "geo", "network", "device"))}
    assert parse(nulls) == parsed


@pytest.mark.parametrize(
    ("section", "field", "low", "high"),
    [
        ("typing", "sample_size", 2, 256),
        ("typing", "interval_mean_ms", 0, 5000),
        ("typing", "interval_stdev_ms", 0, 5000),
        ("touch", "tap_count", 0, 1000),
        ("touch", "interval_mean_ms", 0, 10000),
        ("touch", "interval_stdev_ms", 0, 10000),
        ("device", "os_major", 7, 99),
    ],
)
def test_integer_ranges_are_inclusive(section: str, field: str, low: int, high: int) -> None:
    assert getattr(getattr(parse(with_section(section, **{field: low})), section), field) == low
    assert getattr(getattr(parse(with_section(section, **{field: high})), section), field) == high
    for outside in (low - 1, high + 1):
        with pytest.raises(ValidationError):
            parse(with_section(section, **{field: outside}))


@pytest.mark.parametrize("value", ["8", 8.0, True])
def test_integers_are_strict(value: Any) -> None:
    with pytest.raises(ValidationError):
        parse(with_section("typing", sample_size=value))


@pytest.mark.parametrize(
    ("section", "field"),
    [("typing", "pasted"), ("device", "physical"), ("device", "rooted")],
)
def test_booleans_are_strict(section: str, field: str) -> None:
    with pytest.raises(ValidationError):
        parse(with_section(section, **{field: "true"}))
    with pytest.raises(ValidationError):
        parse(with_section(section, **{field: 1}))


@pytest.mark.parametrize(
    ("path", "field"),
    [
        ((), "lat"),
        ((), "keys"),
        ((), "ip"),
        (("typing",), "keystrokes"),
        (("typing",), "hold_ms"),
        (("touch",), "x"),
        (("geo",), "lat"),
        (("geo",), "lon"),
        (("geo",), "city"),
        (("network",), "ssid"),
        (("network",), "bssid"),
        (("device",), "install_id"),
    ],
)
def test_unknown_fields_are_forbidden_at_every_level(path: tuple[str, ...], field: str) -> None:
    data = signals()
    target = data
    for key in path:
        target[key] = dict(target[key])
        target = target[key]
    target[field] = "synthetic"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        parse(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "app-signals-v2"),
        ("source", "simulator"),
        ("collected_at", "2026-12-15T12:00:00"),  # naive
    ],
)
def test_top_level_values_are_closed(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        parse(signals(**{field: value}))


@pytest.mark.parametrize("scenario", ["travel", "new_wifi", "sim_swap", "pix_burst", "new_device"])
def test_a_scenario_event_names_its_scenario(scenario: str) -> None:
    parsed = parse(signals(source="scenario", scenario=scenario))
    assert parsed.is_scenario
    assert parsed.scenario == scenario


@pytest.mark.parametrize(
    "overrides",
    [
        {"source": "scenario"},
        {"source": "scenario", "scenario": None},
        {"source": "device", "scenario": "travel"},
        {"source": "scenario", "scenario": "earthquake"},
    ],
)
def test_scenario_is_required_iff_source_is_scenario(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        parse(signals(**overrides))


@pytest.mark.parametrize("field", ["password", "pix_amount"])
def test_typed_fields(field: str) -> None:
    assert parse(with_section("typing", field=field)).typing is not None
    with pytest.raises(ValidationError):
        parse(with_section("typing", field="cpf"))


@pytest.mark.parametrize(
    "geohash",
    ["6gyf", "6gyf4c", "6GYF4", "6gyfa", "6gyfi", "6gyfl", "6gyfo", "6gy f", ""],
    ids=["short", "long", "upper", "a", "i", "l", "o", "space", "empty"],
)
def test_geohash_is_exactly_five_base32_chars(geohash: str) -> None:
    with pytest.raises(ValidationError):
        parse(with_section("geo", geohash=geohash))


@pytest.mark.parametrize("permission", ["denied", "unavailable"])
def test_no_fix_without_permission(permission: str) -> None:
    assert parse(signals(geo={"geohash": None, "permission": permission})).geo is not None
    assert parse(signals(geo={"permission": permission})).geo is not None
    with pytest.raises(ValidationError, match="only allowed when permission is granted"):
        parse(signals(geo={"geohash": GEOHASH, "permission": permission}))


def test_granted_without_a_fix_is_unknown() -> None:
    parsed = parse(signals(geo={"geohash": None, "permission": "granted"}))
    assert parsed.geo is not None
    assert parsed.geo.geohash is None


@pytest.mark.parametrize("kind", ["cellular", "offline", "unknown"])
def test_wifi_hash_only_on_wifi(kind: str) -> None:
    assert parse(signals(network={"kind": kind})).network is not None
    with pytest.raises(ValidationError, match="only allowed when kind is wifi"):
        parse(signals(network={"kind": kind, "wifi_hash": WIFI_HASH}))


def test_wifi_without_a_hash_is_allowed() -> None:
    parsed = parse(signals(network={"kind": "wifi", "wifi_hash": None}))
    assert parsed.network is not None
    assert parsed.network.wifi_hash is None


@pytest.mark.parametrize(
    "wifi_hash",
    ["0123456789ABCDEF", "0123456789abcde", "0123456789abcdef0", "0123456789abcdeg", "MyHomeWiFi"],
    ids=["upper", "15", "17", "non-hex", "ssid-like"],
)
def test_wifi_hash_is_16_lowercase_hex(wifi_hash: str) -> None:
    with pytest.raises(ValidationError):
        parse(with_section("network", wifi_hash=wifi_hash))


def test_root_check_is_android_only() -> None:
    ios = {"platform": "ios", "os_major": 17, "physical": True, "app_version": "1.2.3"}
    assert parse(signals(device=ios)).device is not None
    assert parse(signals(device={**ios, "rooted": None})).device is not None
    with pytest.raises(ValidationError, match="only allowed on android"):
        parse(signals(device={**ios, "rooted": False}))


def test_device_flags_may_be_unknown() -> None:
    device = {"platform": "android", "os_major": 7, "app_version": "0.0.1"}
    parsed = parse(signals(device=device))
    assert parsed.device is not None
    assert (parsed.device.physical, parsed.device.rooted) == (None, None)


@pytest.mark.parametrize("platform", ["web", "windows", "IOS"])
def test_platform_is_closed(platform: str) -> None:
    with pytest.raises(ValidationError):
        parse(with_section("device", platform=platform))


@pytest.mark.parametrize("version", ["1.0", "1.0.0.0", "v1.0.0", "01.0.0", "1.0.0-beta", ""])
def test_app_version_is_plain_semver(version: str) -> None:
    with pytest.raises(ValidationError):
        parse(with_section("device", app_version=version))


@pytest.mark.parametrize("version", ["0.0.0", "1.0.0", "12.34.5678"])
def test_app_version_accepts_semver(version: str) -> None:
    assert parse(with_section("device", app_version=version)).device is not None


def test_models_are_frozen() -> None:
    parsed = parse(signals())
    with pytest.raises(ValidationError):
        parsed.source = "scenario"  # type: ignore[assignment]


# --- geohash -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("geohash", "lat", "lon"),
    [
        ("6gyf4", -23.5, -46.6),  # São Paulo area (synthetic use only)
        ("75cm8", -22.9, -43.2),  # Rio de Janeiro area
        ("s0000", 0.0, 0.0),
        ("zzzzz", 90.0, 180.0),
        ("00000", -90.0, -180.0),
    ],
)
def test_geohash_center_rounds_to_the_0_1_degree_cell(geohash: str, lat: float, lon: float) -> None:
    center = geohash_center(geohash)
    location = CoarseLocation(lat=center[0], lon=center[1])
    assert (location.lat, location.lon) == (lat, lon)


def test_geohash_center_is_inside_its_cell() -> None:
    # "s0000": the cell just north-east of (0, 0), about 0.044 x 0.044 degrees.
    lat, lon = geohash_center("s0000")
    assert 0 < lat < 0.044
    assert 0 < lon < 0.044


def test_geohash_center_rejects_characters_outside_the_alphabet() -> None:
    with pytest.raises(InvalidAppSignalsError) as excinfo:
        geohash_center("6gyfa")
    assert "6gyfa" not in excinfo.value.message


# --- mapping -------------------------------------------------------------------------------


def test_no_signals_keeps_the_context_as_sent() -> None:
    location = CoarseLocation(lat=-23.55, lon=-46.63)
    mapped = map_context(None, location, "net-synthetic")
    assert (mapped.location, mapped.network_id, mapped.app_signals) == (
        location,
        "net-synthetic",
        None,
    )


def test_geohash_becomes_location_and_is_dropped() -> None:
    mapped = map_context(parse(signals()), None, None)
    assert mapped.location == CoarseLocation(lat=-23.5, lon=-46.6)
    assert mapped.app_signals is not None
    assert mapped.app_signals.geo is not None
    assert mapped.app_signals.geo.geohash is None
    assert mapped.app_signals.geo.permission == "granted"


def test_wifi_hash_becomes_network_id() -> None:
    mapped = map_context(parse(signals()), None, None)
    assert mapped.network_id == f"wifi:{WIFI_HASH}"


def test_signals_without_geohash_or_wifi_hash_keep_the_sent_context() -> None:
    data = signals(geo={"permission": "denied"}, network={"kind": "cellular"})
    location = CoarseLocation(lat=-22.9, lon=-43.2)
    mapped = map_context(parse(data), location, "carrier-synthetic")
    assert (mapped.location, mapped.network_id) == (location, "carrier-synthetic")
    assert mapped.app_signals == parse(data)


def test_location_and_geohash_conflict() -> None:
    with pytest.raises(ConflictingContextError) as excinfo:
        map_context(parse(signals()), CoarseLocation(lat=0, lon=0), None)
    assert excinfo.value.code == "CONFLICTING_CONTEXT"
    assert GEOHASH not in excinfo.value.message


def test_network_id_and_wifi_hash_conflict() -> None:
    data = signals(geo=None)
    with pytest.raises(ConflictingContextError) as excinfo:
        map_context(parse(data), None, "net-synthetic")
    assert WIFI_HASH not in excinfo.value.message


# --- freshness -----------------------------------------------------------------------------


def _at(delta: timedelta) -> AppSignals:
    return parse(signals(collected_at=(FIXED_NOW + delta).isoformat()))


@pytest.mark.parametrize("delta", [-MAX_AGE, timedelta(0), MAX_CLOCK_SKEW])
def test_fresh_signals_pass(delta: timedelta) -> None:
    check_freshness(_at(delta), FIXED_NOW, FIXED_NOW)


@pytest.mark.parametrize(
    ("delta", "match"),
    [
        (-MAX_AGE - timedelta(milliseconds=1), "more than 5 minutes before"),
        (MAX_CLOCK_SKEW + timedelta(milliseconds=1), "later than"),
    ],
)
def test_stale_or_future_signals_fail(delta: timedelta, match: str) -> None:
    with pytest.raises(InvalidAppSignalsError, match=match) as excinfo:
        check_freshness(_at(delta), FIXED_NOW, FIXED_NOW)
    assert excinfo.value.code == "INVALID_APP_SIGNALS"


def test_freshness_is_checked_against_the_server_clock_too() -> None:
    fresh_for_event = _at(timedelta(0))
    with pytest.raises(InvalidAppSignalsError, match="the server clock"):
        check_freshness(fresh_for_event, FIXED_NOW, FIXED_NOW + MAX_AGE + timedelta(seconds=1))
    with pytest.raises(InvalidAppSignalsError, match="the server clock"):
        check_freshness(fresh_for_event, FIXED_NOW, FIXED_NOW - timedelta(minutes=1))


def test_freshness_is_checked_against_the_event_time() -> None:
    with pytest.raises(InvalidAppSignalsError, match="the event timestamp"):
        check_freshness(_at(timedelta(0)), FIXED_NOW + timedelta(minutes=6), FIXED_NOW)


# --- audit marker and the event ------------------------------------------------------------


FULL_SECTIONS = {
    "device": "present",
    "location": "present",
    "network": "present",
    "typing": "present",
    "touch": "present",
    "location_permission": "granted",
    "network_kind": "wifi",
}


def test_audit_marker_keeps_the_scenario_marker_and_the_sections() -> None:
    assert audit_marker(parse(signals())) == {
        "schema_version": "app-signals-v1",
        "source": "device",
        "scenario": None,
        "sections": FULL_SECTIONS,
    }
    assert audit_marker(parse(signals(source="scenario", scenario="travel"))) == {
        "schema_version": "app-signals-v1",
        "source": "scenario",
        "scenario": "travel",
        "sections": FULL_SECTIONS,
    }


#: Payload key of each marker section (the marker calls ``geo`` "location").
_SECTION_KEYS = {
    "device": "device",
    "location": "geo",
    "network": "network",
    "typing": "typing",
    "touch": "touch",
}


@pytest.mark.parametrize("mask", range(2 ** len(MARKER_SECTIONS)))
def test_marker_sections_for_every_combination_of_sections(mask: int) -> None:
    sent = {name for i, name in enumerate(MARKER_SECTIONS) if mask >> i & 1}
    base = signals()
    data = {k: v for k, v in base.items() if k not in _SECTION_KEYS.values()}
    for name in sent:
        data[_SECTION_KEYS[name]] = base[_SECTION_KEYS[name]]
    sections = marker_sections(parse(data))
    assert sections == {
        **{name: "present" if name in sent else None for name in MARKER_SECTIONS},
        "location_permission": "granted" if "location" in sent else None,
        "network_kind": "wifi" if "network" in sent else None,
    }


def test_explicit_null_sections_are_not_present() -> None:
    nulls = signals(device=None, geo=None, network=None, typing=None, touch=None)
    assert marker_sections(parse(nulls)) == {
        **dict.fromkeys(MARKER_SECTIONS),
        "location_permission": None,
        "network_kind": None,
    }


@pytest.mark.parametrize("permission", ["granted", "denied", "unavailable"])
def test_marker_sections_keep_the_location_permission(permission: str) -> None:
    geo = {"geohash": GEOHASH if permission == "granted" else None, "permission": permission}
    sections = marker_sections(parse(signals(geo=geo)))
    assert sections["location"] == "present"
    assert sections["location_permission"] == permission


@pytest.mark.parametrize("kind", ["wifi", "cellular", "offline", "unknown"])
def test_marker_sections_keep_the_network_kind(kind: str) -> None:
    network = {"kind": kind, "wifi_hash": WIFI_HASH if kind == "wifi" else None}
    sections = marker_sections(parse(signals(network=network)))
    assert sections["network"] == "present"
    assert sections["network_kind"] == kind


def _leaves(value: object) -> list[object]:
    if isinstance(value, dict):
        return [leaf for item in value.values() for leaf in _leaves(item)]
    if isinstance(value, list):
        return [leaf for item in value for leaf in _leaves(item)]
    return [value]


#: The only values a marker may hold: the contract's enums and ``present`` (never a value).
_ALLOWED_MARKER_VALUES = {
    None,
    "app-signals-v1",
    "present",
    *(s.value for s in SignalSource),
    *(s.value for s in DemoScenario),
    *(p.value for p in GeoPermission),
    *(k.value for k in NetworkKind),
}


@pytest.mark.parametrize("platform", ["android", "ios"])
@pytest.mark.parametrize("source", ["device", "scenario"])
def test_the_marker_never_holds_a_signal_value(platform: str, source: str) -> None:
    """Property-style: a realistic SYNTHETIC payload, varied values, and not one of them (nor
    any number) reaches the marker; only enum states and ``present``."""
    for seed in range(25):
        payload = signals(
            source=source,
            scenario="new_wifi" if source == "scenario" else None,
            typing={
                "field": "pix_amount" if seed % 2 else "password",
                "sample_size": 2 + seed,
                "interval_mean_ms": 97 + 13 * seed,
                "interval_stdev_ms": 11 + 7 * seed,
                "pasted": bool(seed % 3),
            },
            touch={
                "tap_count": 3 + seed,
                "interval_mean_ms": 401 + seed,
                "interval_stdev_ms": 77 + seed,
            },
            geo={"geohash": "6gy" + GEOHASH_ALPHABET[seed] * 2, "permission": "granted"},
            network={"kind": "wifi", "wifi_hash": f"{seed:02x}" + "a1b2c3d4e5f607"},
            device={
                "platform": platform,
                "os_major": 10 + seed,
                "physical": bool(seed % 2),
                "rooted": (seed % 2 == 0) if platform == "android" else None,
                "app_version": f"1.{seed}.3",
            },
        )
        marker = audit_marker(parse(payload))
        text = json.dumps(marker)
        leaves = _leaves(marker)
        assert set(leaves) <= _ALLOWED_MARKER_VALUES
        assert not any(isinstance(leaf, int | float) for leaf in leaves)
        for secret in (
            payload["geo"]["geohash"],
            payload["network"]["wifi_hash"],
            payload["device"]["app_version"],
            platform,
            "password",
            "pix_amount",
        ):
            assert secret not in text


def test_older_markers_without_sections_still_read() -> None:
    older = {"schema_version": "app-signals-v1", "source": "scenario", "scenario": "travel"}
    assert marker_source(older) is SignalSource.SCENARIO
    assert marker_scenario(older) == "travel"


def test_the_event_never_dumps_its_app_signals() -> None:
    event = make_event(app_signals=parse(signals()))
    assert event.app_signals is not None
    dumped = event.model_dump(mode="json")
    assert "app_signals" not in dumped
    assert "interval_mean_ms" not in event.model_dump_json()
    assert make_event() == make_event(app_signals=None)
