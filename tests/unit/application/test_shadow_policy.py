"""Shadow policy on the whole decision path (ADR-0029): audit only, never a side effect."""

import asyncio
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.application.decision_service import SKIPPED_IN_SHADOW
from orchestrator.application.inspection import _view
from orchestrator.application.lake_export import LakeExporter, decision_row
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.config import Settings
from orchestrator.domain.enums import UseCase
from orchestrator.domain.otp_suspension import (
    FACE_NOT_ENROLLED,
    OTP_SUSPENDED,
    OtpSuspensionEvent,
    SuspensionKind,
)
from orchestrator.domain.pix_limit import NEW_ACCOUNT_PIX_LIMIT
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.sim_check import SimCheckRule
from orchestrator.infra.lake import ParquetLakeSink, open_lake
from tests.factories import FIXED_NOW, make_context, make_event

POLICY_V3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
POLICY_V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
#: v3 plus the SIM check only: profile change keeps its OTP, so the carrier matters.
SIM_ONLY = POLICY_V3.model_copy(
    update={"version": "policy-sim-only", "sim_check": SimCheckRule(max_days=7)}
)
REGULAR = "subj-synthetic-0001"


def _runtime(active: Any = POLICY_V3, shadow: Any = POLICY_V4, **settings: Any) -> Runtime:
    config = Settings(
        sim_device_latency_ms=0, sim_bureau_latency_ms=0, sim_simswap_latency_ms=0, **settings
    )
    policies = InMemoryPolicyRegistry(PolicySet(active=active, shadow=shadow))
    return build_runtime(config, policies=policies)


def _event(use_case: UseCase, subject: str = REGULAR, value: str | None = None) -> Any:
    consumer = {
        UseCase.PIX: ("pix-app", "CC-3300", "payments"),
        UseCase.PROFILE_CHANGE: ("registry-app", "CC-2210", "registry"),
    }[use_case]
    context = make_context(
        consumer_id=consumer[0],
        cost_center=consumer[1],
        business_unit=consumer[2],
        use_case=use_case,
    )
    return make_event(
        use_case=use_case,
        context=context,
        subject_id=subject,
        value_brl=Decimal(value) if value else None,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


async def _decide(runtime: Runtime, event: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    response: dict[str, Any] = (await runtime.decisions.decide(event)).response
    (entry,) = await runtime.inspection.audit.for_event(event.event_id)
    payload: dict[str, Any] = entry.payload
    return response, payload


async def _costs(runtime: Runtime, event: Any) -> list[str]:
    return sorted(c.item for c in await runtime.inspection.costs.for_event(event.event_id))


async def test_new_account_pix_is_held_in_shadow_only_and_the_shadow_counts_nothing() -> None:
    runtime = _runtime()
    pix = "subj-demo-new-account"
    await _decide(runtime, _event(UseCase.PIX, pix, "2000.00"))  # counted by the active v3

    event = _event(UseCase.PIX, pix, "1500.00")
    response, payload = await _decide(runtime, event)
    assert response["outcome"] in {"allow", "step_up"}
    assert response["policy_version"] == "policy-v3"
    assert payload["pix_limit"] is None  # v3 has no limit

    shadow = payload["shadow"]
    assert shadow["policy_version"] == "policy-v4"
    assert shadow["outcome"] == "manual_review"
    assert shadow["selected_factor"] is None
    assert shadow["reason_codes"][-1] == NEW_ACCOUNT_PIX_LIMIT
    assert shadow["pix_limit"]["window_total_brl"] == "2000.00"
    assert shadow["diverges"] is True
    assert "outcome" in shadow["divergence"]

    # Only the active decisions were counted: 2000 + 1500, nothing from the shadow.
    store = runtime.decisions.pix_volume
    assert store is not None
    total = await store.total(pix, FIXED_NOW.replace(year=2000), FIXED_NOW.replace(year=2100))
    assert total == Decimal("3500.00")


async def test_shadow_opens_no_challenge_and_bills_nothing() -> None:
    plain = _runtime(shadow=None)
    shadowed = _runtime()
    event = _event(UseCase.PROFILE_CHANGE)
    base, _ = await _decide(plain, event)
    response, payload = await _decide(shadowed, event)
    assert response["selected_factor"] == "otp_whatsapp"
    assert payload["shadow"]["selected_factor"] == "face_biometrics"
    assert payload["shadow"]["required_assurance"] == "high"
    assert payload["shadow"]["divergence"] == ["required_assurance", "selected_factor"]
    assert payload["shadow"]["face_enrollment"]["enrolled"] is True
    assert await _costs(shadowed, event) == await _costs(plain, event)
    # One challenge, the active one, for the active factor.
    assert response["challenge_id"] is not None
    ids = {"challenge_id", "challenge_expires_at"}
    assert {k: v for k, v in response.items() if k not in ids} == {
        k: v for k, v in base.items() if k not in ids
    }


async def test_no_enrolled_face_is_a_manual_review_in_shadow_only() -> None:
    runtime = _runtime()
    response, payload = await _decide(runtime, _event(UseCase.PROFILE_CHANGE, "subj-demo-no-face"))
    assert response["outcome"] == "step_up"
    assert payload["face_enrollment"] is None
    assert payload["shadow"]["outcome"] == "manual_review"
    assert payload["shadow"]["reason_codes"][-1] == FACE_NOT_ENROLLED
    assert payload["shadow"]["face_enrollment"]["enrolled"] is False


async def test_the_shadow_never_asks_the_carrier() -> None:
    """A-i: not paid for the shadow, so the SIM is assumed unchanged and that is recorded."""
    runtime = _runtime(shadow=SIM_ONLY)
    event = _event(UseCase.PROFILE_CHANGE, "subj-demo-sim-swap")
    response, payload = await _decide(runtime, event)
    assert response["selected_factor"] == "otp_whatsapp"
    assert payload["sim_check"] is None
    assert payload["shadow"]["sim_check"] == {"status": SKIPPED_IN_SHADOW, "max_days": 7}
    assert payload["shadow"]["selected_factor"] == "otp_whatsapp"
    assert payload["shadow"]["diverges"] is False
    assert "sim_swap_check" not in await _costs(runtime, event)


async def test_the_shadow_reuses_the_carrier_answer_the_active_decision_paid_for() -> None:
    runtime = _runtime(active=SIM_ONLY, shadow=SIM_ONLY.model_copy(update={"version": "copy"}))
    calls: list[Any] = []
    real = runtime.decisions.enricher.sim_check

    async def counted(event: Any, directive: Any = None) -> Any:
        calls.append(event)
        return await real(event, directive)

    runtime.decisions.enricher.sim_check = counted  # type: ignore[method-assign]
    event = _event(UseCase.PROFILE_CHANGE, "subj-demo-sim-swap")
    response, payload = await _decide(runtime, event)
    assert response["selected_factor"] == "face_biometrics"
    assert payload["shadow"]["selected_factor"] == "face_biometrics"
    assert payload["shadow"]["sim_check"] == payload["sim_check"]
    assert payload["shadow"]["sim_check"]["days_since_change"] == 1
    assert len(calls) == 1
    assert (await _costs(runtime, event)).count("sim_swap_check") == 1


async def test_the_shadow_reads_the_otp_suspension_once() -> None:
    runtime = _runtime(shadow=SIM_ONLY)
    store = runtime.decisions.suspensions
    assert store is not None
    suspension = OtpSuspensionEvent(
        suspension_event_id=uuid4(),
        subject_id=REGULAR,
        kind=SuspensionKind.SUSPENDED,
        challenge_id=uuid4(),
        event_id=uuid4(),
        occurred_at=FIXED_NOW,
    )
    reads: list[str] = []

    async def suspensions(subject_id: str) -> Any:
        reads.append(subject_id)
        return (suspension,)

    store.otp_suspensions = suspensions  # type: ignore[method-assign]
    response, payload = await _decide(runtime, _event(UseCase.PROFILE_CHANGE))
    assert response["selected_factor"] == "face_biometrics"
    assert payload["otp_suspended"] is True
    assert payload["shadow"]["otp_suspended"] is True
    assert payload["shadow"]["reason_codes"][-1] == OTP_SUSPENDED
    assert payload["shadow"]["sim_check"] is None  # no OTP left to check the SIM for
    assert reads == [REGULAR]


async def test_a_slow_shadow_times_out_without_touching_the_decision() -> None:
    plain = _runtime(shadow=None)
    runtime = _runtime(shadow_timeout_ms=10)

    async def slow(event: Any) -> Any:
        await asyncio.sleep(1)
        raise AssertionError("unreachable")

    runtime.decisions.enricher.face_enrollment = slow  # type: ignore[method-assign]
    event = _event(UseCase.PROFILE_CHANGE)
    response, payload = await _decide(runtime, event)
    base, _ = await _decide(plain, event)
    assert response["outcome"] == base["outcome"] == "step_up"
    assert payload["shadow"] == {"policy_version": "policy-v4", "error": "TimeoutError"}
    assert await _costs(runtime, event) == await _costs(plain, event)


# -- lake export and /inspect (step 2) ------------------------------------------------------
async def test_the_lake_and_inspect_carry_the_shadow_factor_codes_and_divergence(
    tmp_path: Path,
) -> None:
    runtime = _runtime()
    pix = "subj-demo-new-account"
    await _decide(runtime, _event(UseCase.PIX, pix, "2000.00"))
    held = _event(UseCase.PIX, pix, "1500.00")
    await _decide(runtime, held)
    face = _event(UseCase.PROFILE_CHANGE)
    await _decide(runtime, face)

    (entry,) = await runtime.inspection.audit.for_event(held.event_id)
    row = decision_row(entry)
    assert row["shadow_divergence_kind"] == "stricter"
    assert row["shadow_selected_factor"] is None
    assert row["shadow_reason_codes"][-1] == NEW_ACCOUNT_PIX_LIMIT
    assert row["shadow_pix_limit_reason"] == NEW_ACCOUNT_PIX_LIMIT
    assert row["shadow_error"] is None
    view = _view(entry)
    assert view.shadow_divergence_kind == "stricter"
    assert view.shadow_reason_codes[-1] == NEW_ACCOUNT_PIX_LIMIT

    audit = runtime.inspection.audit
    assert isinstance(audit, InMemoryAuditLog)
    costs = runtime.inspection.costs
    assert isinstance(costs, InMemoryCostLedger)
    exporter = LakeExporter(audit=audit, costs=costs, sink=ParquetLakeSink(tmp_path))
    await exporter.export()
    rows = (
        open_lake(tmp_path)
        .execute(
            "SELECT use_case, shadow_divergence_kind, shadow_selected_factor, "
            "shadow_required_assurance FROM decisions ORDER BY audit_sequence"
        )
        .fetchall()
    )
    assert rows == [
        ("pix", "none", "otp_whatsapp", "substantial"),
        ("pix", "stricter", None, "none"),
        ("profile_change", "stricter", "face_biometrics", "high"),
    ]


async def test_a_skipped_sim_check_and_a_failed_shadow_reach_the_row() -> None:
    runtime = _runtime(shadow=SIM_ONLY)
    event = _event(UseCase.PROFILE_CHANGE, "subj-demo-sim-swap")
    await _decide(runtime, event)
    (entry,) = await runtime.inspection.audit.for_event(event.event_id)
    row = decision_row(entry)
    assert row["shadow_sim_check_status"] == SKIPPED_IN_SHADOW
    assert row["shadow_divergence_kind"] == "none"

    runtime = _runtime(shadow_timeout_ms=10)

    async def slow(event: Any) -> Any:
        await asyncio.sleep(1)

    runtime.decisions.enricher.face_enrollment = slow  # type: ignore[method-assign]
    event = _event(UseCase.PROFILE_CHANGE)
    await _decide(runtime, event)
    (entry,) = await runtime.inspection.audit.for_event(event.event_id)
    row = decision_row(entry)
    assert (row["shadow_divergence_kind"], row["shadow_error"]) == ("error", "TimeoutError")
    assert row["shadow_reason_codes"] is None
    view = _view(entry)
    assert (view.shadow_divergence_kind, view.shadow_error) == ("error", "TimeoutError")
