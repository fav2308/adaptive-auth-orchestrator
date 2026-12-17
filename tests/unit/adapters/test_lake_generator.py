import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.lake_generator import (
    ACCOUNT_TAKEOVER,
    COLUMNS,
    CREDIT_ABUSE,
    GENERATOR_VERSION,
    LEGITIMATE,
    SCENARIOS,
    SIM_SWAP,
    LakeBatch,
    LakeConfig,
    generate,
    row_to_event,
)
from orchestrator.domain.enums import ProviderStatus, UseCase

SMALL = LakeConfig(
    seed=7, subjects=300, events=4000, days=10, end_date=date(2026, 12, 15), fraud_rate=0.03
)


@pytest.fixture(scope="module")
def batch() -> LakeBatch:
    return generate(SMALL)


def _rows(batch: LakeBatch) -> list[dict[str, Any]]:
    return [{name: batch.columns[name][i] for name in COLUMNS} for i in range(batch.rows)]


def test_same_config_same_rows(batch: LakeBatch) -> None:
    assert generate(SMALL).columns == batch.columns


def test_another_seed_other_rows(batch: LakeBatch) -> None:
    other = generate(SMALL.model_copy(update={"seed": 8}))
    assert other.columns["event_id"] != batch.columns["event_id"]


def test_exact_size_window_and_order(batch: LakeBatch) -> None:
    assert batch.rows == SMALL.events
    instants = batch.columns["occurred_at"]
    assert instants == sorted(instants)
    assert all(SMALL.start <= at < SMALL.end for at in instants)
    # Window is 10 Brasília calendar days: 2026-12-06 00:00 -03:00 .. 2026-12-16 00:00 -03:00.
    assert SMALL.start.isoformat() == "2026-12-06T03:00:00+00:00"
    assert SMALL.end.isoformat() == "2026-12-16T03:00:00+00:00"
    assert len(set(batch.columns["event_id"])) == batch.rows


def test_fraud_share_and_every_scenario(batch: LakeBatch) -> None:
    counts = batch.scenario_counts()
    assert set(counts) == set(SCENARIOS)
    assert all(count > 0 for count in counts.values())
    fraud = sum(batch.columns["label_is_fraud"])
    assert fraud == batch.rows - counts[LEGITIMATE]
    # Attacks are whole sequences, so the share overshoots the target by at most one attack.
    assert SMALL.events * SMALL.fraud_rate <= fraud <= SMALL.events * SMALL.fraud_rate + 60


def test_labels_are_consistent(batch: LakeBatch) -> None:
    for row in _rows(batch):
        if row["label_scenario"] == LEGITIMATE:
            assert row["label_is_fraud"] is False
            assert row["label_attack_id"] is None
        else:
            assert row["label_is_fraud"] is True
            assert row["label_attack_id"] is not None


def test_ids_are_opaque(batch: LakeBatch) -> None:
    """An id never tells whether it belongs to an attack."""
    pattern = re.compile(r"^(subj|dev)-[0-9a-f]{12}$")
    for name in ("subject_id", "device_id"):
        assert all(pattern.match(value) for value in batch.columns[name])


def test_every_row_is_a_valid_domain_event(batch: LakeBatch) -> None:
    allowed = {c.consumer_id: c for c in SYNTHETIC_CONSUMERS}
    for row in _rows(batch):
        event, signals = row_to_event(row)
        consumer = allowed[event.context.consumer_id]
        assert event.context.cost_center == consumer.cost_center
        assert event.context.business_unit == consumer.business_unit
        assert event.context.use_case in consumer.allowed_use_cases
        assert (signals.device is None) == (row["device_trust_score"] is None)
        assert (signals.bureau is None) == (row["bureau_kyc_status"] is None)


def test_provider_outages_lower_confidence() -> None:
    lake = generate(SMALL.model_copy(update={"device_outage_rate": 0.5, "bureau_outage_rate": 0.5}))
    confidences = set()
    for row in _rows(lake)[:500]:
        _, signals = row_to_event(row)
        confidences.add(signals.confidence)
        statuses = {p.provider: p.status for p in signals.providers}
        assert (statuses["device-sim"] is ProviderStatus.OK) == (signals.device is not None)
    assert confidences == {0.0, 0.4, 0.6, 1.0}


def test_money_is_decimal_cents(batch: LakeBatch) -> None:
    for row in _rows(batch):
        value = row["value_brl"]
        use_case = UseCase(row["use_case"])
        if use_case is UseCase.PIX:
            assert isinstance(value, Decimal)
        if use_case in (UseCase.LOGIN, UseCase.PROFILE_CHANGE):
            assert value is None
        if value is not None:
            assert value > 0
            assert value == value.quantize(Decimal("0.01"))


def test_attacks_look_like_their_scenario(batch: LakeBatch) -> None:
    rows = [r for r in _rows(batch) if r["device_trust_score"] is not None]

    def mismatch_rate(scenario: str) -> float:
        picked = [r["device_location_mismatch"] for r in rows if r["label_scenario"] == scenario]
        return sum(picked) / len(picked)

    assert mismatch_rate(ACCOUNT_TAKEOVER) > 0.5 > mismatch_rate(LEGITIMATE)
    # Credit abuse: one farm device serves several new accounts.
    subjects_per_device: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r["label_scenario"] == CREDIT_ABUSE:
            subjects_per_device[r["device_id"]].add(r["subject_id"])
    assert max(len(s) for s in subjects_per_device.values()) >= 3


def test_manifest_describes_the_batch(batch: LakeBatch) -> None:
    manifest = batch.manifest()
    assert manifest["synthetic"] is True
    assert manifest["generator_version"] == GENERATOR_VERSION
    assert manifest["rows"] == SMALL.events
    assert manifest["config"]["seed"] == 7
    assert manifest["config"]["end_date"] == "2026-12-15"
    assert sum(manifest["scenarios"].values()) == SMALL.events
    assert manifest["label_columns"] == ["label_is_fraud", "label_scenario", "label_attack_id"]
    assert manifest == generate(SMALL).manifest()


@pytest.mark.parametrize(
    "update",
    [{"events": 10}, {"subjects": 1}, {"days": 0}, {"fraud_rate": 0.0}, {"fraud_rate": 0.5}],
)
def test_config_bounds(update: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        LakeConfig.model_validate({**SMALL.model_dump(), **update})


def test_networks_and_places_are_habitual_for_customers_and_new_for_attackers(
    batch: LakeBatch,
) -> None:
    rows = _rows(batch)
    pattern = re.compile(r"^net-[0-9a-f]{12}$")
    assert all(pattern.match(r["network_id"]) for r in rows if r["network_id"] is not None)
    legit = [r for r in rows if not r["label_is_fraud"]]
    networks: dict[str, defaultdict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in legit:
        if r["network_id"] is not None:
            networks[r["subject_id"]][r["network_id"]] += 1
    # Most legitimate events reuse one of the subject's networks.
    reused = sum(n for per in networks.values() for n in per.values() if n > 1)
    assert reused / len(legit) > 0.7
    missing = sum(r["network_id"] is None for r in legit) / len(legit)
    assert 0.005 < missing < 0.05
    assert all((r["geo_lat"] is None) == (r["geo_lon"] is None) for r in rows)
    # An account takeover never comes from a network the victim used legitimately.
    for r in rows:
        if r["label_scenario"] == ACCOUNT_TAKEOVER:
            assert r["network_id"] not in networks[r["subject_id"]]
    event, _ = row_to_event(next(r for r in legit if r["geo_lat"] is not None))
    assert event.location is not None
    assert event.network_id is not None
    assert GENERATOR_VERSION == "synthetic-lake-v6"


def test_the_carrier_answer_marks_sim_swaps() -> None:
    """ADR-0026: SIM-swap rows show a change hours before; others rarely; some get no answer."""
    rows = _rows(generate(SMALL.model_copy(update={"sim_check_outage_rate": 0.05})))
    up = [r for r in rows if r["sim_check_up"]]
    assert 0.9 < len(up) / len(rows) < 0.99
    assert all(r["sim_days_since_change"] is None for r in rows if not r["sim_check_up"])
    swaps = [r for r in up if r["label_scenario"] == SIM_SWAP]
    assert swaps
    assert {r["sim_days_since_change"] for r in swaps} <= {0, 1}
    others = [r for r in up if r["label_scenario"] != SIM_SWAP]
    changed = [r for r in others if r["sim_days_since_change"] is not None]
    assert len(changed) < 0.02 * len(others)
    assert all(0 <= r["sim_days_since_change"] < 30 for r in changed)


def test_the_carrier_answer_does_not_move_the_other_columns(batch: LakeBatch) -> None:
    """Hashed, not drawn: changing its rates leaves every other column as it was."""
    other = generate(SMALL.model_copy(update={"sim_check_outage_rate": 0.3}))
    for name in COLUMNS:
        if not name.startswith("sim_"):
            assert other.columns[name] == batch.columns[name], name


def test_new_accounts_have_a_face_and_some_old_ones_do_not() -> None:
    """ADR-0032 (D-i): an account opened since onboarding enrolled faces always has one; of
    the older accounts, ``no_face_rate`` never enrolled one, the same on every event."""
    since = datetime(2026, 11, 20, tzinfo=UTC)  # young accounts opened before the window
    rows = _rows(generate(SMALL.model_copy(update={"face_onboarding_since": since})))
    by_subject: defaultdict[str, set[bool]] = defaultdict(set)
    new: list[dict[str, Any]] = []
    old: list[dict[str, Any]] = []
    for r in rows:
        age = r["bureau_account_age_days"]
        if age is None:
            continue
        by_subject[r["subject_id"]].add(r["face_enrolled"])
        opened = r["occurred_at"] - timedelta(days=age)
        (new if opened >= since else old).append(r)
    assert new
    assert all(r["face_enrolled"] for r in new)
    old_subjects = {r["subject_id"] for r in old}
    without = {r["subject_id"] for r in old if not r["face_enrolled"]}
    assert 0.01 < len(without) / len(old_subjects) < 0.12
    # The answer is the subject's, except across the go-live day of a new account.
    assert sum(len(v) > 1 for v in by_subject.values()) <= len(new)


def test_face_enrollment_follows_the_config(batch: LakeBatch) -> None:
    everyone = generate(SMALL.model_copy(update={"no_face_rate": 0.0}))
    assert all(everyone.columns["face_enrolled"])
    nobody = generate(SMALL.model_copy(update={"no_face_rate": 1.0, "face_onboarding_since": None}))
    assert not any(nobody.columns["face_enrolled"])
    # Hashed, not drawn: the other columns stay as they were.
    for name in COLUMNS:
        if name != "face_enrolled":
            assert nobody.columns[name] == batch.columns[name], name


def _opened_in_window(rows: list[dict[str, Any]], config: LakeConfig) -> dict[str, list[Any]]:
    """Legitimate subjects whose account was opened in the window, after its first day."""
    by_subject: defaultdict[str, list[Any]] = defaultdict(list)
    for r in rows:
        if not r["label_is_fraud"] and r["bureau_account_age_days"] is not None:
            by_subject[r["subject_id"]].append(r)
    return {
        subject: subject_rows
        for subject, subject_rows in by_subject.items()
        if min(
            r["occurred_at"] - timedelta(days=r["bureau_account_age_days"]) for r in subject_rows
        )
        # After the first day: an older account can be 0 days old when the window starts.
        >= config.start + timedelta(days=1)
    }


def test_some_legitimate_accounts_are_opened_inside_the_window(batch: LakeBatch) -> None:
    """Decisions A and B: about 8% of legitimate subjects open their account inside the window,
    on one new phone, and act only after the opening."""
    rows = _rows(batch)
    new = _opened_in_window(rows, SMALL)
    legit = {r["subject_id"] for r in rows if not r["label_is_fraud"]}
    assert 0.03 < len(new) / len(legit) < 0.15
    for subject_rows in new.values():
        # One opening day for every event (an event before it would break this).
        opened = {
            (r["occurred_at"] - timedelta(days=r["bureau_account_age_days"])).date()
            for r in subject_rows
        }
        assert max(opened) - min(opened) <= timedelta(days=1)
        first = min(subject_rows, key=lambda r: r["occurred_at"])
        if first["device_age_days"] is not None:
            assert abs(first["device_age_days"] - first["bureau_account_age_days"]) <= 1
    devices = [len({r["device_id"] for r in rs}) for rs in new.values()]
    assert sum(d == 1 for d in devices) / len(devices) > 0.9


def test_no_account_is_opened_inside_the_window_at_rate_zero() -> None:
    config = SMALL.model_copy(update={"new_account_rate": 0.0})
    assert not _opened_in_window(_rows(generate(config)), config)
