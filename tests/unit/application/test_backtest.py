"""Backtest engine on hand-built labeled events (ADR-0017)."""

import dataclasses
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.policy_registry_memory import POLICIES_DIR, load_policy_file
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.backtest import (
    SCORERS,
    Backtester,
    BacktestReport,
    Candidate,
    render_markdown,
)
from orchestrator.domain.attack_matrix import AttackMatrix
from orchestrator.domain.enums import FactorType, UseCase
from orchestrator.domain.features import FeatureSnapshot
from orchestrator.domain.signals import (
    BureauSignals,
    DeviceSignals,
    KycStatus,
    ProviderOutcome,
    ProviderStatus,
    Signals,
)
from orchestrator.domain.sim_check import SimCheckRule, SimSignal
from orchestrator.ports.backtest import LabeledEvent
from tests.factories import FIXED_NOW, make_context, make_event
from tests.unit.domain.test_features import device, subject

POLICY = load_policy_file(POLICIES_DIR / "policy-v1.toml")
V1 = Candidate(SCORERS["rules-v1"], POLICY)
V2 = Candidate(SCORERS["rules-v2"], POLICY)
START = FIXED_NOW.replace(hour=0)
END = START + timedelta(days=1)


def _signals(*, emulator: bool = False, kyc: KycStatus = KycStatus.VERIFIED) -> Signals:
    return Signals(
        device=DeviceSignals(
            device_id="d", trust_score=0.9, device_age_days=400, is_emulator=emulator
        ),
        bureau=BureauSignals(kyc_status=kyc, fraud_flags=0, account_age_days=900),
        providers=(
            ProviderOutcome(provider="device-sim", status=ProviderStatus.OK, latency_ms=0),
            ProviderOutcome(provider="bureau-sim", status=ProviderStatus.OK, latency_ms=0),
        ),
        confidence=1.0,
    )


def _item(
    hour: int,
    *,
    fraud: bool = False,
    scenario: str = "legitimate",
    use_case: UseCase = UseCase.LOGIN,
    value: str | None = None,
    signals: Signals | None = None,
    subject_id: str = "subj-a",
    device_id: str = "dev-a",
    attack: str | None = None,
) -> LabeledEvent:
    context = (
        make_context(
            consumer_id="pix-app",
            cost_center="CC-3300",
            business_unit="payments",
            use_case=use_case,
        )
        if use_case is UseCase.PIX
        else make_context(use_case=use_case)
    )
    event = make_event(
        use_case=use_case,
        value_brl=Decimal(value) if value else None,
        event_id=uuid4(),
        context=context,
        subject_id=subject_id,
        device_id=device_id,
        timestamp=START + timedelta(hours=hour),
    )
    return LabeledEvent(
        event=event,
        signals=signals or _signals(),
        is_fraud=fraud,
        scenario=scenario,
        attack_id=attack,
    )


ITEMS = [
    _item(1),  # clean legit login: allow
    _item(2, fraud=True, scenario="account_takeover", signals=_signals(emulator=True), attack="a1"),
    # Clean signals, but the device is a farm: only v2 sees it.
    _item(3, fraud=True, scenario="credit_abuse", device_id="dev-farm", attack="a2"),
    _item(13, use_case=UseCase.PIX, value="100.00"),  # Pix floor: password
    _item(14, signals=_signals(kyc=KycStatus.REJECTED)),  # security floor: deny
]


class _Source:
    def __init__(self, items: Sequence[LabeledEvent]) -> None:
        self.items = items
        self.calls: list[tuple[datetime, set[str], set[str]]] = []

    def events(self, start: datetime, end: datetime) -> list[LabeledEvent]:
        return [i for i in self.items if start <= i.event.timestamp < end]

    def features(
        self, as_of: datetime, subject_ids: Collection[str], device_ids: Collection[str]
    ) -> FeatureSnapshot:
        self.calls.append((as_of, set(subject_ids), set(device_ids)))
        seen = as_of - timedelta(days=3)
        farm = device(
            device_id="dev-farm", as_of=as_of, first_seen_at=seen, distinct_subjects_30d=9
        )
        known = (device(device_id="dev-a", as_of=as_of, first_seen_at=seen), farm)
        return FeatureSnapshot(
            as_of=as_of,
            subjects=(subject(subject_id="subj-a", as_of=as_of, last_event_at=seen),),
            devices=tuple(d for d in known if d.device_id in device_ids),
        )


def _run(
    candidates: list[Candidate], refresh: timedelta = timedelta(days=1)
) -> tuple[BacktestReport, _Source]:
    source = _Source(ITEMS)
    backtester = Backtester(source, SYNTHETIC_CONSUMERS, synthetic_price_catalog())
    report = backtester.run(candidates, START, END, refresh=refresh, priced_at=FIXED_NOW)
    return report, source


def test_counts_outcomes_attacks_friction_and_cost() -> None:
    report, source = _run([V1])
    assert source.calls == []  # v1 needs no features
    (v1,) = report.candidates
    o = v1.overall
    assert (report.events, o.fraud_events, o.legit_events) == (5, 2, 3)
    assert (o.fraud_allowed, o.fraud_step_up) == (1, 1)
    assert (o.legit_allowed, o.legit_step_up, o.legit_denied) == (1, 1, 1)
    assert (o.attacks, o.attacks_intercepted) == (2, 1)
    assert o.fraud_intercept_rate == 0.5
    assert o.legit_friction_rate == round(2 / 3, 4)
    assert o.legit_step_up_factors == {"transactional_password": 1}
    # Password (1) for the Pix, deny (5) for the rejected KYC.
    assert o.legit_friction_points == 6
    assert o.legit_mean_friction == 2.0
    # Every event called both providers: 0.08 + 0.35.
    assert o.enrichment_cost_brl == Decimal("2.1500")
    assert o.factor_cost_brl > 0
    assert o.cost_per_1k_events_brl == ((o.enrichment_cost_brl + o.factor_cost_brl) * 200).quantize(
        Decimal("0.0001")
    )
    assert set(v1.by_use_case) == {"login", "pix"}
    assert v1.by_scenario["account_takeover"].fraud_step_up_factors
    assert v1.by_scenario["legitimate"].fraud_events == 0
    assert report.price_version == "synthetic-2026-12"
    assert (v1.scorer_version, v1.policy_version, v1.name) == (
        "rules-v1",
        "policy-v1",
        "rules-v1+policy-v1",
    )


def test_v2_reads_point_in_time_features_once_per_window() -> None:
    report, source = _run([V1, V2], refresh=timedelta(hours=12))
    # Two windows; each asks only for the ids of its own events, as of the window start.
    assert [call[0] for call in source.calls] == [START, START + timedelta(hours=12)]
    assert source.calls[0][1:] == ({"subj-a"}, {"dev-a", "dev-farm"})
    assert source.calls[1][1:] == ({"subj-a"}, {"dev-a"})
    v1, v2 = report.candidates
    assert v1.by_scenario["credit_abuse"].fraud_allowed == 1
    assert v2.by_scenario["credit_abuse"].fraud_allowed == 0
    assert v2.overall.attacks_intercepted == 2
    assert report.refresh_hours == 12


def test_validation() -> None:
    backtester = Backtester(_Source(ITEMS), SYNTHETIC_CONSUMERS, synthetic_price_catalog())
    with pytest.raises(ValueError, match="candidate"):
        backtester.run([], START, END, priced_at=FIXED_NOW)
    with pytest.raises(ValueError, match="refresh"):
        backtester.run([V1], START, END, refresh=timedelta(0), priced_at=FIXED_NOW)
    with pytest.raises(ValueError, match="refresh"):
        backtester.run([V1], END, START, priced_at=FIXED_NOW)


def test_empty_window_has_no_rates() -> None:
    backtester = Backtester(_Source([]), SYNTHETIC_CONSUMERS, synthetic_price_catalog())
    report = backtester.run([V1, V2], START, END, priced_at=FIXED_NOW)
    overall = report.candidates[0].overall
    assert report.events == 0
    assert overall.fraud_intercept_rate is None
    assert overall.cost_per_1k_events_brl is None
    assert overall.fraud_stop_rate is None
    text = render_markdown(report)
    assert "| Fraud events challenged or blocked (any step-up) | - | - |" in text
    assert "| Fraud events stopped (attack matrix) | - | - |" in text


def test_markdown_compares_with_the_baseline_and_json_round_trips() -> None:
    report, _ = _run([V1, V2])
    text = render_markdown(report)
    assert text.startswith("# Backtest (SYNTHETIC data)")
    assert "Baseline for deltas: rules-v1+policy-v1" in text
    assert (
        "| Fraud events challenged or blocked (any step-up) | 50.00% | 100.00% (+50.00 pp) |"
        in text
    )
    # Both frauds were stepped up with factors their attacks defeat: none is stopped.
    assert "| Fraud events stopped (attack matrix) | 0.00% | 0.00% (=) |" in text
    assert "Attack matrix: attack-matrix-v1" in text
    assert "| Legit events denied | 1 | 1 (=) |" in text
    assert "## By scenario: credit_abuse" in text
    assert "## By use case: pix" in text
    again = BacktestReport.model_validate_json(report.model_dump_json())
    assert again == report


def test_a_step_up_stops_a_fraud_only_with_a_factor_that_resists_the_attack() -> None:
    """ADR-0025: a takeover asked for a password (Pix floor) was challenged, not stopped."""
    items = [
        _item(
            1,
            fraud=True,
            scenario="account_takeover",
            use_case=UseCase.PIX,
            value="100.00",
            attack="a1",
        ),
        _item(
            2,
            fraud=True,
            scenario="account_takeover",
            signals=_signals(kyc=KycStatus.REJECTED),
            attack="a2",
        ),
        _item(3, fraud=True, scenario="new_scam", use_case=UseCase.PIX, value="50.00", attack="a3"),
    ]
    report = Backtester(_Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog()).run(
        [V1], START, END, priced_at=FIXED_NOW
    )
    overall = report.candidates[0].overall
    assert overall.fraud_step_up_factors == {"transactional_password": 2}
    assert (overall.fraud_allowed, overall.fraud_denied) == (0, 1)
    assert overall.fraud_intercept_rate == 1.0
    # Only the deny stops: the password falls to a takeover, and an unknown attack (not in the
    # matrix) defeats every factor.
    assert (overall.fraud_stopped, overall.attacks_stopped) == (1, 1)
    assert overall.fraud_stop_rate == pytest.approx(0.3333)
    assert overall.attack_stop_rate == pytest.approx(0.3333)
    assert overall.fraud_value_allowed_brl == Decimal(0)
    assert overall.fraud_value_unstopped_brl == Decimal("150.0000")

    lenient = AttackMatrix(
        version="m-test", defeated={"account_takeover": frozenset({FactorType.OTP_SMS})}
    )
    backtester = Backtester(
        _Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog(), attack_matrix=lenient
    )
    report = backtester.run([V1], START, END, priced_at=FIXED_NOW)
    assert report.attack_matrix_version == "m-test"
    assert report.candidates[0].overall.fraud_stopped == 2
    assert report.candidates[0].overall.fraud_value_unstopped_brl == Decimal("50.0000")


def test_reports_saved_before_the_attack_matrix_still_load() -> None:
    report, _ = _run([V1])
    data = report.model_dump(mode="json")
    del data["attack_matrix_version"]
    for key in ("fraud_stopped", "attacks_stopped", "fraud_value_unstopped_brl"):
        del data["candidates"][0]["overall"][key]
    old = BacktestReport.model_validate(data)
    assert old.attack_matrix_version == ""
    assert old.candidates[0].overall.fraud_stopped == 0


def test_the_sim_check_moves_a_sim_swap_off_otp() -> None:
    """ADR-0026: with the SIM check, an OTP after a recent SIM change becomes biometrics."""
    v3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
    # v3 plus the SIM check only (policy-v4 also asks for face on every profile change).
    v4 = v3.model_copy(update={"version": "policy-sim-only", "sim_check": SimCheckRule(max_days=7)})

    def change(hour: int, sim: SimSignal | None, scenario: str = "sim_swap") -> LabeledEvent:
        item = _item(hour, fraud=scenario != "legitimate", scenario=scenario, attack="s1")
        context = make_context(
            consumer_id="registry-app",
            cost_center="CC-2210",
            business_unit="registry",
            use_case=UseCase.PROFILE_CHANGE,
        )
        event = item.event.model_copy(update={"context": context})
        return LabeledEvent(
            event=event,
            signals=item.signals,
            is_fraud=item.is_fraud,
            scenario=item.scenario,
            attack_id=item.attack_id if item.is_fraud else None,
            sim=sim,
        )

    items = [
        change(1, SimSignal(days_since_change=0)),
        change(2, None),  # the carrier did not answer
        change(3, SimSignal(), scenario="legitimate"),
    ]
    report = Backtester(_Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog()).run(
        [Candidate(SCORERS["rules-v1"], v3), Candidate(SCORERS["rules-v1"], v4)],
        START,
        END,
        priced_at=FIXED_NOW,
    )
    before, after = (c.overall for c in report.candidates)
    assert before.fraud_step_up_factors == {"otp_whatsapp": 2}
    assert before.fraud_stopped == 0
    assert after.fraud_step_up_factors == {"face_biometrics": 2}
    assert after.fraud_stopped == 2
    # The legitimate user keeps the OTP; only the answered checks are billed (R$ 0.04 each).
    assert after.legit_step_up_factors == {"otp_whatsapp": 1}
    assert after.enrichment_cost_brl - before.enrichment_cost_brl == Decimal("0.0800")


def test_a_failed_face_on_profile_change_suspends_otp_in_the_replay() -> None:
    """ADR-0027: the attacker fails face on the profile change; OTP is then suspended for
    the subject, so their next login asks for face too, until the customer passes it."""
    v3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
    v4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")

    def on(hour: int, item: LabeledEvent) -> LabeledEvent:
        event = item.event.model_copy(update={"event_id": UUID(int=hour, version=4)})
        return dataclasses.replace(item, event=event)

    emulator = _signals(emulator=True)
    ato = {"fraud": True, "scenario": "account_takeover", "attack": "a9", "subject_id": "subj-v"}
    items = [
        on(1, _item(1, use_case=UseCase.PROFILE_CHANGE, **ato)),  # type: ignore[arg-type]
        on(2, _item(2, signals=emulator, **ato)),  # type: ignore[arg-type]
        on(3, _item(3, signals=emulator, subject_id="subj-v")),  # the customer: face, passes
        on(4, _item(4, signals=emulator, subject_id="subj-v")),  # restored: OTP again
    ]
    report = Backtester(_Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog()).run(
        [Candidate(SCORERS["rules-v1"], v3), Candidate(SCORERS["rules-v1"], v4)],
        START,
        END,
        priced_at=FIXED_NOW,
    )
    before, after = (c.overall for c in report.candidates)
    assert before.fraud_step_up_factors == {"otp_whatsapp": 2}
    assert before.fraud_stopped == 0
    assert (before.otp_suspensions, before.legit_otp_suspended_events) == (0, 0)
    assert after.fraud_step_up_factors == {"face_biometrics": 2}
    assert after.fraud_stopped == 2
    assert after.legit_step_up_factors == {"face_biometrics": 1, "otp_whatsapp": 1}
    assert (after.otp_suspensions, after.legit_otp_suspended_events) == (1, 1)
    profile = report.candidates[1].by_use_case["profile_change"]
    assert profile.otp_suspensions == 1
    assert "OTP suspensions (failed face on profile change)" in render_markdown(report)


def test_the_new_account_pix_limit_holds_the_pix_over_the_limit() -> None:
    """ADR-0028: the replay keeps its own rolling window per subject."""
    v3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
    v4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
    bureau = BureauSignals(kyc_status=KycStatus.VERIFIED, fraud_flags=0, account_age_days=3)
    young = _signals().model_copy(update={"bureau": bureau})
    mule = {"fraud": True, "scenario": "mule_account", "attack": "m1", "subject_id": "subj-m"}
    items = [
        _item(1, use_case=UseCase.PIX, value="2500.00", signals=young, **mule),  # type: ignore[arg-type]
        _item(2, use_case=UseCase.PIX, value="900.00", signals=young, **mule),  # type: ignore[arg-type]
        # The same amounts on an old account: no limit.
        _item(3, use_case=UseCase.PIX, value="2500.00", subject_id="subj-old"),
        _item(4, use_case=UseCase.PIX, value="900.00", subject_id="subj-old"),
        # A young legitimate account, 25 h later: its first Pix left the window.
        _item(5, use_case=UseCase.PIX, value="2500.00", signals=young, subject_id="subj-y"),
        _item(30, use_case=UseCase.PIX, value="900.00", signals=young, subject_id="subj-y"),
    ]
    report = Backtester(_Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog()).run(
        [Candidate(SCORERS["rules-v1"], v3), Candidate(SCORERS["rules-v1"], v4)],
        START,
        START + timedelta(days=2),
        priced_at=FIXED_NOW,
    )
    before, after = (c.overall for c in report.candidates)
    assert (before.pix_limit_reviews, before.fraud_review) == (0, 0)
    assert (after.pix_limit_reviews, after.legit_pix_limit_reviews) == (1, 0)
    assert after.fraud_review == 1
    assert after.fraud_stopped == before.fraud_stopped + 1
    assert "Pix held by the new-account limit" in render_markdown(report)


def _aged(days: int | None) -> Signals:
    signals = _signals()
    bureau = signals.bureau
    assert bureau is not None
    if days is None:
        return signals.model_copy(update={"bureau": None})
    return signals.model_copy(
        update={"bureau": bureau.model_copy(update={"account_age_days": days})}
    )


def test_a_bureau_checked_face_counts_by_account_opening_date() -> None:
    """ADR-0031: accounts opened since the bureau went live have a bureau-checked face."""
    since = START - timedelta(days=30)
    checked_only = AttackMatrix(
        version="m-bureau",
        defeated={"credit_abuse": frozenset({FactorType.TRANSACTIONAL_PASSWORD})},
        defeated_if_bureau_checked={"credit_abuse": frozenset()},
    )
    items = [
        _item(  # opened 10 days ago: checked, the password now resists
            1,
            fraud=True,
            scenario="credit_abuse",
            use_case=UseCase.CREDIT_REQUEST,
            value="2000.00",
            signals=_aged(10),
            attack="a1",
        ),
        _item(  # opened long before the bureau: not checked
            2,
            fraud=True,
            scenario="credit_abuse",
            use_case=UseCase.CREDIT_REQUEST,
            value="3000.00",
            signals=_aged(900),
            attack="a2",
        ),
    ]
    backtester = Backtester(
        _Source(items),
        SYNTHETIC_CONSUMERS,
        synthetic_price_catalog(),
        attack_matrix=checked_only,
        face_bureau_since=since,
    )
    assert [backtester.bureau_checked(i) for i in items] == [True, False]
    assert not backtester.bureau_checked(_item(3, signals=_aged(None)))  # unknown age
    report = backtester.run([V1], START, END, priced_at=FIXED_NOW)
    overall = report.candidates[0].overall
    assert overall.fraud_step_up_factors == {"transactional_password": 2}
    assert overall.fraud_stopped == 1
    assert overall.fraud_value_unstopped_brl == Decimal("3000.0000")
    assert report.face_bureau_since == since
    text = render_markdown(report)
    assert f"accounts opened since {since.date().isoformat()} have a bureau-checked face" in text

    # Not live: nobody is checked, and the report says so.
    off = Backtester(
        _Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog(), attack_matrix=checked_only
    )
    assert not off.bureau_checked(items[0])
    report = off.run([V1], START, END, priced_at=FIXED_NOW)
    assert report.candidates[0].overall.fraud_stopped == 0
    assert "not live (no bureau-checked face)" in render_markdown(report)


def test_the_report_segments_by_account_age() -> None:
    """ADR-0033: younger than 30 days, older, or unknown (bureau down)."""
    items = [
        _item(1, signals=_aged(3)),
        _item(2, signals=_aged(29), subject_id="subj-b"),
        _item(3, signals=_aged(30), subject_id="subj-c"),
        _item(4, signals=_aged(None), subject_id="subj-d"),
    ]
    backtester = Backtester(_Source(items), SYNTHETIC_CONSUMERS, synthetic_price_catalog())
    report = backtester.run([V1], START, END, priced_at=FIXED_NOW)
    ages = report.candidates[0].by_account_age
    assert list(ages) == ["under_30_days", "30_days_or_more", "unknown"]
    assert [m.events for m in ages.values()] == [2, 1, 1]
    text = render_markdown(report)
    assert text.index("## By account age: under_30_days") < text.index(
        "## By account age: 30_days_or_more"
    )
    data = report.model_dump(mode="json")
    del data["candidates"][0]["by_account_age"]  # a report saved before ADR-0033
    assert BacktestReport.model_validate(data).candidates[0].by_account_age == {}
