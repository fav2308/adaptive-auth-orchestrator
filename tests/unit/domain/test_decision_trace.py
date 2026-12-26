"""Decision trace and search (ADR-0045): reshaping the audit payload, never recomputing."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.decision_search import DecisionQuery, matches, row
from orchestrator.domain.decision_trace import build_trace
from orchestrator.domain.enums import CostCategory
from tests.factories import make_context

EVENT = str(uuid4())
AT = datetime(2026, 12, 17, 13, 0, tzinfo=UTC)


def _payload(**extra: Any) -> dict[str, Any]:
    return {
        "event": {
            "event_id": EVENT,
            "channel": "app",
            "value_brl": "1500.00",
            "subject_id": "subj-synthetic-0042",
            "device_id": "dev-synthetic-0042",
            "context": {
                "consumer_id": "pix-app",
                "cost_center": "CC-3300",
                "business_unit": "payments",
                "use_case": "pix",
            },
        },
        "assessment": {
            "score": 35,
            "confidence": 0.5,
            "reason_codes": ["DEVICE_NEW"],
            "scorer_version": "rules-v1",
            "signals_snapshot": {
                "providers": [
                    {"provider": "device-sim", "status": "ok", "latency_ms": 12},
                    {"provider": "bureau-sim", "status": "timeout", "latency_ms": 250},
                ]
            },
        },
        "policy_result": {
            "outcome": "step_up",
            "required_assurance": "substantial",
            "policy_version": "policy-v4",
            "reason_codes": ["DEVICE_NEW"],
        },
        "decision": {
            "outcome": "manual_review",
            "required_assurance": 3,
            "selected_factor": None,
            "policy_version": "policy-v4",
            "reason_codes": ["DEVICE_NEW", "NEW_ACCOUNT_PIX_LIMIT"],
        },
        "factor_choice": None,
        "cost_estimate": {
            "enrichment_cost_brl": "0.1500",
            "estimated_factor_cost_brl": "0.0000",
            "factor_estimate_basis": "unit_cost / expected_success_rate",
        },
        "latency_ms": 270,
        **extra,
    }


def _cost(
    provider: str, amount: str, category: CostCategory = CostCategory.ENRICHMENT
) -> CostEvent:
    value = Decimal(amount)
    return CostEvent(
        cost_event_id=uuid4(),
        context=make_context(),
        category=category,
        item=f"{provider}-call",
        provider=provider,
        unit_cost_brl=value,
        cost_brl=value,
        price_version="prices-v1",
        triggered_by_event_id=uuid4(),
        timestamp=AT,
    )


def test_an_older_decision_shows_provider_times_and_no_stage_times() -> None:
    trace = build_trace(_payload(), AT.isoformat(), [_cost("device-sim", "0.1000")])
    assert [s.stage for s in trace.stages] == ["enrichment", "scoring", "policy", "rules"]
    assert all(s.latency_ms is None for s in trace.stages)
    assert trace.measured_ms is None and trace.latency_ms == 270
    device, bureau = trace.stages[0].steps
    assert (device.name, device.status, device.latency_ms) == ("device-sim", "ok", 12.0)
    assert device.cost_brl == Decimal("0.1000") and bureau.cost_brl == 0
    assert bureau.status == "timeout" and trace.degraded
    assert trace.stages[1].steps[0].status == "degraded"
    assert trace.required_assurance == "high"
    assert trace.stages[2].steps[0].facts == {"required_assurance": "substantial"}
    assert trace.cost_brl == Decimal("0.1000")
    factor = trace.stages[3].steps[-1]
    assert (factor.name, factor.status) == ("factor", "none")
    dumped = trace.model_dump_json()
    assert "subj-synthetic" not in dumped and "dev-synthetic" not in dumped


def test_rules_shadow_and_stage_times() -> None:
    payload = _payload(
        timings_ms={"enrichment": 260.5, "scoring": 0.04, "policy": 0.1, "rules": 3.2, "shadow": 1},
        pix_limit={
            "account_age_days": 3,
            "window_hours": 24,
            "window_total_brl": "2000.00",
            "limit_brl": "1000.00",
            "reason": "NEW_ACCOUNT_PIX_LIMIT",
        },
        otp_suspended=True,
        sim_check={
            "provider": "carrier-sim",
            "status": "ok",
            "latency_ms": 30,
            "days_since_change": 400,
            "max_days": 7,
            "excluded_factors": [],
        },
        face_enrollment={
            "provider": "face-sim",
            "status": "ok",
            "latency_ms": 9,
            "enrolled": False,
        },
        shadow={
            "policy_version": "policy-v5",
            "outcome": "deny",
            "diverges": True,
            "divergence": ["outcome"],
        },
        shadow_score={"scorer_version": "rules-v2", "error": "ValueError"},
    )
    costs = [_cost("carrier-sim", "0.0500"), _cost("someone-else", "0.0100", CostCategory.FACTOR)]
    trace = build_trace(payload, AT.isoformat(), costs)
    assert [s.stage for s in trace.stages] == ["enrichment", "scoring", "policy", "rules", "shadow"]
    assert trace.measured_ms == pytest.approx(264.84)
    rules = {s.name: s for s in trace.stages[3].steps}
    assert list(rules) == ["face_enrollment", "pix_limit", "otp_suspended", "sim_check", "factor"]
    assert rules["pix_limit"].status == "held"
    assert rules["pix_limit"].facts["limit_brl"] == "1000.00"
    assert "account_age_days" not in rules["pix_limit"].facts
    assert rules["otp_suspended"].status == "applied"
    assert rules["sim_check"].cost_brl == Decimal("0.0500") and rules["sim_check"].latency_ms == 30
    assert rules["face_enrollment"].status == "ok" and rules["face_enrollment"].latency_ms == 9
    policy, scorer = trace.stages[4].steps
    assert (policy.name, policy.status) == ("policy-v5", "diverges")
    assert (scorer.name, scorer.status) == ("rules-v2", "error")
    assert [c.provider for c in trace.other_costs] == ["someone-else"]
    assert trace.cost_brl == Decimal("0.0600")


def _entry(payload: dict[str, Any], sequence: int = 1) -> AuditEntry:
    return AuditEntry(
        sequence=sequence,
        audit_id=uuid4(),
        type="decision",
        event_id=uuid4(),
        payload=payload,
        timestamp=AT,
        hash_prev="0" * 64,
        hash="1" * 64,
    )


def test_query_matches_each_field() -> None:
    entry = _entry(_payload())
    assert matches(DecisionQuery(), entry)
    hits = [
        DecisionQuery(use_case="pix"),
        DecisionQuery(consumer_id="pix-app", cost_center="CC-3300"),
        DecisionQuery(outcome="manual_review", reason_code="NEW_ACCOUNT_PIX_LIMIT"),
        DecisionQuery(min_score=35, max_score=35),
        DecisionQuery(since=AT, until=datetime(2026, 12, 18, tzinfo=UTC)),
    ]
    misses = [
        DecisionQuery(use_case="login"),
        DecisionQuery(outcome="allow"),
        DecisionQuery(reason_code="DEVICE_ROOTED"),
        DecisionQuery(min_score=36),
        DecisionQuery(max_score=34),
        DecisionQuery(until=AT),
    ]
    assert all(matches(q, entry) for q in hits)
    assert not any(matches(q, entry) for q in misses)


def test_query_rejects_crossed_ranges() -> None:
    with pytest.raises(ValidationError):
        DecisionQuery(min_score=50, max_score=10)
    with pytest.raises(ValidationError):
        DecisionQuery(since=AT, until=AT)


def test_row_has_the_list_facts_and_no_ids() -> None:
    result = row(_entry(_payload(shadow={"diverges": False}), sequence=7))
    assert result.sequence == 7 and result.outcome == "manual_review" and result.score == 35
    assert result.value_brl == Decimal("1500.00") and result.cost_brl == Decimal("0.1500")
    assert result.degraded and result.shadow_diverges is False and result.latency_ms == 270
    assert "subj-" not in result.model_dump_json()
    bare = row(_entry({"event": {}, "decision": {}}))
    assert bare.score is None and bare.cost_brl is None and not bare.degraded


# -- app signals (ADR-0052, step 5.8) ---------------------------------------------------------
#: SYNTHETIC values that are in the audit payload and must never come out of the trace.
_CELL = {"lat": -23.5, "lon": -46.6}
_WIFI = "wifi:0123456789abcdef"


def _app_payload(source: str = "scenario", scenario: str | None = "new_wifi") -> dict[str, Any]:
    payload = _payload(
        app_signals={"schema_version": "app-signals-v1", "source": source, "scenario": scenario},
        shadow_score={
            "scorer_version": "rules-v4",
            "score": 62,
            "reason_codes": ["DEVICE_NEW", "WIFI_NEW_NETWORK", "TYPING_PASTED_CREDENTIAL"],
            "outcome": "step_up",
            "diverges": True,
            "subject_features": {"networks_90d": [_WIFI]},
            "app_rules": {
                "weights": "provisional",
                "cadence_z": 4.2,
                "sample_size": 8,
                "baseline_count": 6,
                "baseline_available": True,
                "pix_count_1h": 3,
                "reason_codes": ["WIFI_NEW_NETWORK", "TYPING_PASTED_CREDENTIAL", "NOT_AN_APP_CODE"],
            },
        },
    )
    payload["event"] = {**payload["event"], "location": _CELL, "network_id": _WIFI}
    return payload


def test_a_scenario_decision_shows_its_app_signals_as_facts_only() -> None:
    trace = build_trace(_app_payload(), AT.isoformat(), [])
    assert trace.app_scenario == "new_wifi"
    app = trace.app_signals
    assert app is not None
    assert (app.schema_version, app.source, app.scenario) == (
        "app-signals-v1",
        "scenario",
        "new_wifi",
    )
    assert app.location_recorded and app.wifi_network_recorded
    assert app.reason_codes == ()
    shadow = app.shadow
    assert shadow is not None
    assert (shadow.scorer_version, shadow.score, shadow.weights) == ("rules-v4", 62, "provisional")
    assert shadow.typing_measured and shadow.sample_size == 8
    assert (shadow.baseline_available, shadow.baseline_count, shadow.pix_count_1h) == (True, 6, 3)
    assert shadow.reason_codes == ("WIFI_NEW_NETWORK", "TYPING_PASTED_CREDENTIAL")
    assert set(app.glossary) == {"WIFI_NEW_NETWORK", "TYPING_PASTED_CREDENTIAL"}
    assert "Wi-Fi" in app.glossary["WIFI_NEW_NETWORK"]
    dumped = trace.model_dump_json()
    for leaked in (
        "0123456789abcdef",
        "wifi:",
        "-23.5",
        "-46.6",
        "cadence_z",
        "4.2",
        "networks_90d",
    ):
        assert leaked not in dumped, leaked


def test_a_device_decision_without_shadow_app_rules() -> None:
    payload = _app_payload(source="device", scenario=None)
    payload["shadow_score"] = {"scorer_version": "rules-v4", "error": "TimeoutError"}
    payload["event"] = {**payload["event"], "location": None, "network_id": "cell:abc"}
    payload["decision"] = {
        **payload["decision"],
        "reason_codes": ["APP_DEVICE_ROOTED", "DEVICE_NEW"],
    }
    trace = build_trace(payload, AT.isoformat(), [])
    app = trace.app_signals
    assert app is not None and trace.app_scenario is None
    assert (app.source, app.scenario, app.shadow) == ("device", None, None)
    assert not app.location_recorded and not app.wifi_network_recorded
    assert app.reason_codes == ("APP_DEVICE_ROOTED",)
    assert list(app.glossary) == ["APP_DEVICE_ROOTED"]


def test_typing_not_measured_and_odd_values_read_as_unknown() -> None:
    payload = _app_payload()
    payload["shadow_score"]["app_rules"] = {
        "weights": None,
        "sample_size": None,
        "baseline_count": True,
        "baseline_available": "yes",
        "pix_count_1h": None,
        "reason_codes": "WIFI_NEW_NETWORK",
    }
    shadow = build_trace(payload, AT.isoformat(), []).app_signals.shadow  # type: ignore[union-attr]
    assert shadow is not None
    assert not shadow.typing_measured and shadow.weights is None
    assert (shadow.baseline_count, shadow.baseline_available, shadow.reason_codes) == (
        None,
        None,
        (),
    )


def test_an_older_marker_has_no_sections() -> None:
    app = build_trace(_app_payload(), AT.isoformat(), []).app_signals
    assert app is not None and app.sections is None
    assert '"sections":null' in build_trace(_app_payload(), AT.isoformat(), []).model_dump_json()


def test_the_trace_shows_the_marker_sections() -> None:
    payload = _app_payload()
    payload["app_signals"]["sections"] = {
        "device": "present",
        "location": "present",
        "network": None,
        "typing": "present",
        "touch": None,
        "location_permission": "denied",
        "network_kind": None,
    }
    app = build_trace(payload, AT.isoformat(), []).app_signals
    assert app is not None and app.sections is not None
    assert app.sections.model_dump() == {
        "device": "present",
        "location": "present",
        "network": "absent",
        "typing": "present",
        "touch": "absent",
        "location_permission": "denied",
        "network_kind": None,
    }


def test_odd_section_values_never_pass_through() -> None:
    payload = _app_payload()
    payload["app_signals"]["sections"] = {
        "device": "6gyf4",
        "location": True,
        "location_permission": "-23.5,-46.6",
        "network_kind": "MyHomeWiFi",
    }
    trace = build_trace(payload, AT.isoformat(), [])
    sections = trace.app_signals.sections  # type: ignore[union-attr]
    assert sections is not None
    assert {sections.device, sections.location, sections.network} == {"absent"}
    assert (sections.location_permission, sections.network_kind) == (None, None)
    dumped = trace.model_dump_json()
    assert "6gyf4" not in dumped and "MyHomeWiFi" not in dumped and "-23.5" not in dumped
    payload["app_signals"]["sections"] = "present"
    assert build_trace(payload, AT.isoformat(), []).app_signals.sections is None  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "marker",
    [None, {"source": "phone"}, {"schema_version": "app-signals-v1"}, "scenario"],
)
def test_no_app_signals_section_without_a_readable_marker(marker: object) -> None:
    payload = _payload() if marker is None else _payload(app_signals=marker)
    trace = build_trace(payload, AT.isoformat(), [])
    assert trace.app_signals is None and trace.app_scenario is None


def test_query_by_origin_and_the_row_marker() -> None:
    scenario = _entry(_app_payload())
    device = _entry(_app_payload(source="device", scenario=None))
    other = _entry(_payload())
    odd = _entry(_payload(app_signals={"source": "phone"}))
    by_origin = {
        origin: [
            e for e in (scenario, device, other, odd) if matches(DecisionQuery(origin=origin), e)
        ]
        for origin in ("app", "scenario", "other")
    }
    assert by_origin == {"app": [device], "scenario": [scenario], "other": [other, odd]}
    assert (row(scenario).app_source, row(scenario).app_scenario) == ("scenario", "new_wifi")
    assert (row(device).app_source, row(device).app_scenario) == ("device", None)
    assert (row(other).app_source, row(other).app_scenario) == (None, None)
    with pytest.raises(ValidationError):
        DecisionQuery(origin="bank")  # type: ignore[arg-type]
    dumped = row(scenario).model_dump_json()
    assert "wifi:" not in dumped and "-23.5" not in dumped
