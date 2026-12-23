"""Pure bank rules. SYNTHETIC values only."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel, ValidationError

from bank_sim.domain.app_signals import AppSignals, InvalidAppSignalsError, check_app_signals
from bank_sim.domain.cpf import is_valid_cpf, mask_cpf, synthetic_cpf
from bank_sim.domain.credit import CreditOutOfRangeError, simulate
from bank_sim.domain.ids import (
    derive_token,
    device_id_for,
    event_id_for,
    request_fingerprint,
    subject_id,
)
from bank_sim.domain.money import Amount, brl
from bank_sim.domain.passwords import WeakPasswordError, check_new_password
from bank_sim.domain.pix import (
    InvalidPixKeyError,
    KeyType,
    PeriodLimit,
    PixLimitExceededError,
    PixLimits,
    check_limits,
    key_type,
    local_midnight,
    period_at,
    recipient_for,
)
from bank_sim.domain.regions import region_for
from bank_sim.domain.synthetic import (
    IDENTITY_POOL,
    SEED_CUSTOMERS,
    SYNTHETIC_CPFS,
    account_number,
)
from bank_sim.domain.why import SwitchReason, WhyCategory, switch_reason, why_category
from tests.helpers import GEOHASH_SP, signals

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # 12:00 in Brasília


# --- CPF and seed data -------------------------------------------------------------------


def test_synthetic_cpfs_match_the_orchestrator_formula() -> None:
    # Values of the orchestrator's synthetic_cpf (ADR-0051) for the same seeds.
    assert [synthetic_cpf(s) for s in (5501, 5601, 5620)] == [
        "14356241908",
        "14435431955",
        "14450478029",
    ]
    assert all(is_valid_cpf(c) for c in SYNTHETIC_CPFS)
    assert len(SYNTHETIC_CPFS) == len(SEED_CUSTOMERS) + len(IDENTITY_POOL) == 25
    assert not is_valid_cpf("11111111111")
    assert not is_valid_cpf("12345678900")
    assert mask_cpf("12345678901") == "***.456.789-**"


def test_synthetic_cpf_avoids_a_repeated_digit_base() -> None:
    # 100_000_000 + 7919 * seed ends up all ones for no seed in range, but the guard exists.
    assert all(len(set(synthetic_cpf(s)[:9])) > 1 for s in range(2000))


def test_seed_data_is_synthetic() -> None:
    assert [c.customer_no for c in SEED_CUSTOMERS] == [1, 2, 3, 4, 5]
    assert all(c.email.endswith("@exemplo.test") for c in SEED_CUSTOMERS)
    assert all(i.email.endswith("@exemplo.test") for i in IDENTITY_POOL)
    assert [i.customer_no for i in IDENTITY_POOL] == list(range(101, 121))
    assert len({i.identity_id for i in IDENTITY_POOL}) == 20
    assert account_number(1).startswith("0001-000001-")


# --- Ids and tokens ----------------------------------------------------------------------


def test_event_id_is_uuid5_of_the_key_and_ids_never_carry_the_install() -> None:
    key = "6f7b0b0a-0000-4000-8000-000000000001"
    assert event_id_for(key) == event_id_for(key)
    assert event_id_for(key).version == 5
    install = UUID("11111111-1111-4111-8111-111111111111")
    device = device_id_for(install, b"k")
    assert device.startswith("bank-dev-") and len(device) == len("bank-dev-") + 16
    assert str(install) not in device
    assert device != device_id_for(install, b"other-key")
    assert subject_id(3) == "bank-cust-3"


def test_tokens_are_derived_and_fingerprints_are_keyed() -> None:
    token = derive_token(b"s", "install:x", "k", "session")
    assert len(token) == 43
    assert token == derive_token(b"s", "install:x", "k", "session")
    assert token != derive_token(b"s", "install:x", "k", "flow")
    assert request_fingerprint(b"a", "{}") != request_fingerprint(b"b", "{}")


# --- Money -------------------------------------------------------------------------------


class _Money(BaseModel):
    amount: Amount


@pytest.mark.parametrize("bad", [10.5, 10, True, "0", "-1", "1.001", "1e3", "NaN", " 1"])
def test_amounts_are_positive_decimals_never_floats(bad: Any) -> None:
    with pytest.raises(ValidationError):
        _Money(amount=bad)


def test_amounts_serialize_as_strings() -> None:
    assert _Money(amount="10").model_dump(mode="json") == {"amount": "10.00"}
    assert brl("1.5") == Decimal("1.50")
    with pytest.raises(ValueError, match="never"):
        brl(1.5)  # type: ignore[arg-type]


# --- App signals -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("section", "field"),
    [("geo", "lat"), ("network", "ssid"), ("network", "bssid"), ("typing", "keys"), (None, "ip")],
)
def test_raw_fields_are_refused(section: str | None, field: str) -> None:
    raw = signals(NOW)
    target = raw[section] if section else raw
    target[field] = "x"
    with pytest.raises(ValidationError):
        AppSignals.model_validate(raw)


@pytest.mark.parametrize(
    "change",
    [
        {"source": "scenario"},
        {"scenario": "travel"},
        {"geo": {"geohash": GEOHASH_SP, "permission": "denied"}},
        {"network": {"kind": "cellular", "wifi_hash": "0123456789abcdef"}},
        {"device": {"platform": "ios", "os_major": 18, "rooted": False, "app_version": "1.0.0"}},
        {
            "typing": {
                "field": "password",
                "sample_size": 1,
                "interval_mean_ms": 1,
                "interval_stdev_ms": 1,
                "pasted": False,
            }
        },
    ],
)
def test_inconsistent_signals_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AppSignals.model_validate(signals(NOW, **change))


def test_forwarded_signals_are_what_the_app_sent() -> None:
    raw = signals(NOW, touch=None)
    del raw["typing"]
    parsed = AppSignals.model_validate(raw)
    forwarded = parsed.forwarded()
    assert "typing" not in forwarded
    assert forwarded["touch"] is None
    assert forwarded["network"] == raw["network"]


def test_the_bank_guards_scenarios_and_freshness() -> None:
    scenario = AppSignals.model_validate(signals(NOW, source="scenario", scenario="travel"))
    check_app_signals(scenario, now=NOW, demo=True)
    with pytest.raises(InvalidAppSignalsError, match="demo"):
        check_app_signals(scenario, now=NOW, demo=False)
    device = AppSignals.model_validate(signals(NOW))
    check_app_signals(None, now=NOW, demo=False)
    with pytest.raises(InvalidAppSignalsError, match="5 minutes"):
        check_app_signals(device, now=NOW + timedelta(minutes=6), demo=False)
    with pytest.raises(InvalidAppSignalsError, match="future"):
        check_app_signals(device, now=NOW - timedelta(minutes=1), demo=False)


# --- Why categories ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (["DEVICE_NEW"], WhyCategory.NEW_DEVICE),
        (["LOCATION_MISMATCH"], WhyCategory.NEW_PLACE),
        (["HIGH_VALUE"], WhyCategory.HIGH_VALUE),
        (["SIM_CHANGED_RECENTLY"], WhyCategory.RECENT_CHANGE),
        (["NEW_ACCOUNT_PIX_LIMIT"], WhyCategory.NEW_ACCOUNT),
        (["NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE", "ACCOUNT_NEW"], WhyCategory.PROTECTION_MODE),
        (["DEVICE_EMULATOR"], WhyCategory.PROTECTION_MODE),
        (["FRAUD_FLAGS", "KYC_REJECTED"], WhyCategory.PROTECTION_MODE),
        (["HIGH_VALUE", "DEVICE_NEW"], WhyCategory.NEW_DEVICE),
        ([], WhyCategory.PROTECTION_MODE),
        (["SECURITY_FLOOR_APPLIED"], WhyCategory.SECURITY_FLOOR),
        (["SECURITY_FLOOR_APPLIED", "HIGH_VALUE"], WhyCategory.HIGH_VALUE),
        (["SECURITY_FLOOR_APPLIED", "DEGRADED_SIGNALS"], WhyCategory.PROTECTION_MODE),
        (["SECURITY_FLOOR_APPLIED", "UNKNOWN_CODE"], WhyCategory.PROTECTION_MODE),
        (["SECURITY_FLOOR_DENY"], WhyCategory.PROTECTION_MODE),
    ],
)
def test_reason_codes_map_to_one_customer_safe_category(
    codes: list[str], expected: WhyCategory
) -> None:
    assert why_category(codes) is expected


def test_a_binding_is_explained_as_a_new_device_unless_degraded_or_changed() -> None:
    assert why_category([], binding=True) is WhyCategory.NEW_DEVICE
    assert why_category(["HIGH_VALUE"], binding=True) is WhyCategory.NEW_DEVICE
    assert why_category(["DEGRADED_SIGNALS"], binding=True) is WhyCategory.PROTECTION_MODE
    assert why_category(["SIM_CHANGED_RECENTLY"], binding=True) is WhyCategory.RECENT_CHANGE
    assert why_category(["SECURITY_FLOOR_APPLIED"], binding=True) is WhyCategory.NEW_DEVICE


def test_switch_reasons_hide_the_codes() -> None:
    assert switch_reason(["SIM_CHANGED_RECENTLY"]) is SwitchReason.SIM
    assert switch_reason(["CHALLENGE_FACTOR_UNAVAILABLE"]) is SwitchReason.SEND_FAILED
    assert switch_reason(["OTP_SUSPENDED_FACE_REQUIRED"]) is SwitchReason.OTP_SUSPENDED
    assert switch_reason(["DEVICE_NEW"]) is None


# --- Passwords ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["123", "12345", "abcd", "1111", "1234", "4321", "6789"])
def test_weak_passwords_are_refused(bad: str) -> None:
    with pytest.raises(WeakPasswordError):
        check_new_password(bad)


def test_good_passwords_pass() -> None:
    for good in ("2468", "1357", "9021"):
        check_new_password(good)


# --- Pix ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "kind"),
    [
        (synthetic_cpf(9), KeyType.CPF),
        ("+5511555000999", KeyType.PHONE),
        ("someone@exemplo.test", KeyType.EMAIL),
        ("6f7b0b0a-0000-4000-8000-000000000001", KeyType.RANDOM),
    ],
)
def test_pix_keys_are_typed_and_the_recipient_is_masked(key: str, kind: KeyType) -> None:
    assert key_type(key) is kind
    recipient = recipient_for(key)
    assert recipient.key_type is kind
    assert key not in recipient.masked_key
    assert recipient == recipient_for(key)
    assert recipient.name.endswith(".")


@pytest.mark.parametrize("bad", ["12345678900", "hello", "+1555", "a@b"])
def test_bad_pix_keys_are_refused(bad: str) -> None:
    with pytest.raises(InvalidPixKeyError):
        key_type(bad)


def test_periods_follow_brasilia_time() -> None:
    assert period_at(NOW).value == "day"
    assert period_at(datetime(2026, 12, 22, 23, 30, tzinfo=UTC)).value == "night"  # 20:30
    assert period_at(datetime(2026, 12, 22, 8, 0, tzinfo=UTC)).value == "night"  # 05:00
    assert local_midnight(NOW).hour == 0


def test_limits_per_pix_and_per_day() -> None:
    limits = PixLimits(
        day=PeriodLimit(per_pix_brl=Decimal(1000), per_day_brl=Decimal(1500)),
        night=PeriodLimit(per_pix_brl=Decimal(100), per_day_brl=Decimal(200)),
    )
    check_limits(limits, Decimal(1000), Decimal(0), NOW)
    with pytest.raises(PixLimitExceededError, match="per-Pix"):
        check_limits(limits, Decimal("1000.01"), Decimal(0), NOW)
    with pytest.raises(PixLimitExceededError, match="daily"):
        check_limits(limits, Decimal(600), Decimal(1000), NOW)
    with pytest.raises(PixLimitExceededError):
        check_limits(limits, Decimal(150), Decimal(0), datetime(2026, 12, 23, 1, tzinfo=UTC))


# --- Credit ------------------------------------------------------------------------------


def test_credit_simulation_is_a_price_table_in_decimal() -> None:
    sim = simulate(
        Decimal("10000.00"),
        12,
        monthly_rate=Decimal("0.0249"),
        limit=Decimal(30000),
        today=date(2026, 12, 22),
    )
    assert sim.installment_brl == Decimal("974.28")
    assert sim.total_brl == sim.installment_brl * 12
    assert sim.cet_monthly_pct == sim.monthly_rate_pct == Decimal("2.49")
    assert sim.yearly_rate_pct == Decimal("34.33")
    assert sim.first_due_date == date(2027, 1, 21)


@pytest.mark.parametrize(("amount", "n"), [("499.99", 12), ("30000.01", 12), ("1000", 7)])
def test_credit_outside_the_offer_is_refused(amount: str, n: int) -> None:
    with pytest.raises(CreditOutOfRangeError):
        simulate(
            Decimal(amount),
            n,
            monthly_rate=Decimal("0.02"),
            limit=Decimal(30000),
            today=date(2026, 12, 22),
        )


# --- Regions -----------------------------------------------------------------------------


def test_regions_are_states_never_coordinates() -> None:
    assert region_for(GEOHASH_SP) == "São Paulo"
    assert region_for("7nxz0") is not None  # Northeast coast
    assert region_for("u09tv") is None  # Paris: outside Brazil
    assert region_for(None) is None
