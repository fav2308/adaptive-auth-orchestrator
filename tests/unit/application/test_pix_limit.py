"""New-account Pix limit (ADR-0028): rule, counter, decision and backtest."""

from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from orchestrator.adapters.pix_volume_memory import InMemoryPixVolumeStore
from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.config import Settings
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from orchestrator.domain.pix_limit import (
    NEW_ACCOUNT_PIX_LIMIT,
    NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE,
    NewAccountPixLimit,
    applies,
    hold_for_review,
    limit_reason,
)
from orchestrator.domain.policy_lifecycle import PolicySet
from tests.factories import FIXED_NOW, make_context, make_event

RULE = NewAccountPixLimit(max_account_age_days=30, limit_brl=Decimal("3000.00"), window_hours=24)
POLICY_V3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
POLICY_V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
NEW = "subj-demo-new-account"


def _pix(value: str, subject: str = NEW) -> Any:
    context = make_context(
        consumer_id="pix-app",
        cost_center="CC-3300",
        business_unit="payments",
        use_case=UseCase.PIX,
    )
    return make_event(
        use_case=UseCase.PIX,
        context=context,
        value_brl=Decimal(value),
        subject_id=subject,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


# -- domain ---------------------------------------------------------------------------------
def test_policy_v4_has_the_limit_and_v3_does_not() -> None:
    assert POLICY_V4.new_account_pix_limit == RULE
    assert POLICY_V3.new_account_pix_limit is None


def test_rule_bounds() -> None:
    with pytest.raises(ValidationError):
        NewAccountPixLimit(max_account_age_days=0, limit_brl=Decimal(1), window_hours=24)
    with pytest.raises(ValidationError):
        NewAccountPixLimit(max_account_age_days=30, limit_brl=Decimal(0), window_hours=24)
    with pytest.raises(ValidationError):
        NewAccountPixLimit(max_account_age_days=30, limit_brl=Decimal(1), window_hours=169)
    with pytest.raises(ValidationError):  # money is never float
        NewAccountPixLimit(max_account_age_days=30, limit_brl=3000.0, window_hours=24)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("event", "age", "expected"),
    [
        (_pix("100.00"), 29, True),
        (_pix("100.00"), 30, False),  # 30 days or older: not new
        (_pix("100.00"), None, True),  # unknown age (bureau down) counts as new
        (_pix("1.00").model_copy(update={"value_brl": None}), 1, False),  # no value
        (make_event(use_case=UseCase.LOGIN), 1, False),
    ],
)
def test_applies(event: Any, age: int | None, expected: bool) -> None:
    assert applies(RULE, event, age) is expected


@pytest.mark.parametrize(
    ("value", "total", "expected"),
    [
        ("1000.00", "2000.00", None),  # exactly the limit: allowed
        ("1000.01", "2000.00", NEW_ACCOUNT_PIX_LIMIT),
        ("3000.01", "0", NEW_ACCOUNT_PIX_LIMIT),  # a single Pix over the limit
        ("1.00", None, NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE),  # counter down: fail safe
    ],
)
def test_limit_reason(value: str, total: str | None, expected: str | None) -> None:
    window = Decimal(total) if total is not None else None
    assert limit_reason(RULE, Decimal(value), window) == expected


def _decision(outcome: Outcome) -> Decision:
    step_up = outcome is Outcome.STEP_UP
    return Decision(
        event_id=uuid4(),
        outcome=outcome,
        required_assurance=AssuranceLevel.SUBSTANTIAL if step_up else AssuranceLevel.NONE,
        selected_factor=FactorType.OTP_WHATSAPP if step_up else None,
        policy_version="policy-v4",
        reason_codes=("HIGH_VALUE_PIX",),
    )


@pytest.mark.parametrize("outcome", [Outcome.ALLOW, Outcome.STEP_UP])
def test_an_allowed_or_stepped_up_pix_is_held(outcome: Outcome) -> None:
    held = hold_for_review(_decision(outcome), NEW_ACCOUNT_PIX_LIMIT)
    assert held.outcome is Outcome.MANUAL_REVIEW
    assert held.selected_factor is None
    assert held.required_assurance is AssuranceLevel.NONE
    assert held.reason_codes == ("HIGH_VALUE_PIX", NEW_ACCOUNT_PIX_LIMIT)


@pytest.mark.parametrize("outcome", [Outcome.DENY, Outcome.MANUAL_REVIEW])
def test_a_stricter_outcome_is_kept(outcome: Outcome) -> None:
    decision = _decision(outcome)
    assert hold_for_review(decision, NEW_ACCOUNT_PIX_LIMIT) is decision


# -- memory counter -------------------------------------------------------------------------
async def test_memory_counter_window_and_idempotence() -> None:
    store = InMemoryPixVolumeStore()
    first, second = uuid4(), uuid4()
    await store.add("s", first, Decimal("100.00"), FIXED_NOW - timedelta(hours=25))
    await store.add("s", second, Decimal("40.50"), FIXED_NOW - timedelta(hours=1))
    await store.add("s", second, Decimal("40.50"), FIXED_NOW - timedelta(hours=1))  # again
    since = FIXED_NOW - timedelta(hours=24)
    assert await store.total("s", since, FIXED_NOW) == Decimal("40.50")
    assert await store.total("s", since - timedelta(hours=2), FIXED_NOW) == Decimal("140.50")
    assert await store.total("other", since, FIXED_NOW) == Decimal(0)


# -- decision (in-memory runtime) -----------------------------------------------------------
def _runtime(policy: Any = POLICY_V4) -> Runtime:
    settings = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0, sim_simswap_latency_ms=0)
    return build_runtime(settings, policies=InMemoryPolicyRegistry(PolicySet(active=policy)))


async def _decide(runtime: Runtime, event: Any) -> dict[str, Any]:
    response: dict[str, Any] = (await runtime.decisions.decide(event)).response
    return response


async def _payload(runtime: Runtime, event: Any) -> dict[str, Any]:
    (entry,) = await runtime.inspection.audit.for_event(event.event_id)
    payload: dict[str, Any] = entry.payload
    return payload


async def test_a_new_account_over_its_24h_limit_goes_to_review() -> None:
    runtime = _runtime()
    first = await _decide(runtime, _pix("2000.00"))
    assert first["outcome"] == "step_up"  # high-value floor; counted toward the window

    over = _pix("1500.00")
    held = await _decide(runtime, over)
    assert held["outcome"] == "manual_review"
    assert held["selected_factor"] is None
    assert held["challenge_id"] is None
    assert held["reason_codes"][-1] == NEW_ACCOUNT_PIX_LIMIT
    payload = await _payload(runtime, over)
    assert payload["pix_limit"] == {
        "account_age_days": 5,
        "window_hours": 24,
        "window_total_brl": "2000.00",
        "limit_brl": "3000.00",
        "reason": NEW_ACCOUNT_PIX_LIMIT,
    }
    assert payload["sim_check"] is None  # held before any OTP: the carrier is not paid

    # The held Pix is not counted: a small one still fits under the limit.
    small = await _decide(runtime, _pix("900.00"))
    assert small["outcome"] in {"allow", "step_up"}


async def test_an_old_account_has_no_limit() -> None:
    runtime = _runtime()
    event = _pix("5000.00", subject="subj-synthetic-0001")  # simulator: 60+ days
    decision = await _decide(runtime, event)
    assert decision["outcome"] == "step_up"
    assert (await _payload(runtime, event))["pix_limit"] is None


async def test_policy_v3_has_no_limit() -> None:
    runtime = _runtime(POLICY_V3)
    decision = await _decide(runtime, _pix("5000.00"))
    assert decision["outcome"] == "step_up"


async def test_unknown_age_counts_as_new() -> None:
    """Bureau down: the age is unknown, so the limit applies (fail safe)."""
    runtime = _runtime()
    offline = "subj-demo-bureau-offline"
    for _ in range(3):  # under R$ 1,000 a degraded Pix is stepped up, and counted
        assert (await _decide(runtime, _pix("900.00", subject=offline)))["outcome"] == "step_up"
    event = _pix("900.00", subject=offline)
    decision = await _decide(runtime, event)
    assert decision["outcome"] == "manual_review"
    assert decision["reason_codes"][-1] == NEW_ACCOUNT_PIX_LIMIT
    assert (await _payload(runtime, event))["pix_limit"]["account_age_days"] is None


async def test_a_stricter_outcome_wins_but_the_rule_is_audited() -> None:
    """A high-value Pix with the bureau down is denied: the hold does not soften it."""
    runtime = _runtime()
    event = _pix("3500.00", subject="subj-demo-bureau-offline")
    assert (await _decide(runtime, event))["outcome"] == "deny"
    assert (await _payload(runtime, event))["pix_limit"]["reason"] == NEW_ACCOUNT_PIX_LIMIT


class _Broken:
    async def total(self, *_: Any) -> Decimal:
        raise ConnectionError("redis down")

    async def count(self, *_: Any) -> int:
        raise ConnectionError("redis down")

    async def add(self, *_: Any) -> None:
        raise ConnectionError("redis down")


async def test_counter_down_sends_a_new_account_to_review() -> None:
    runtime = _runtime()
    runtime.decisions.pix_volume = _Broken()
    event = _pix("10.00")
    decision = await _decide(runtime, event)
    assert decision["outcome"] == "manual_review"
    assert decision["reason_codes"][-1] == NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE
    assert (await _payload(runtime, event))["pix_limit"]["window_total_brl"] is None


async def test_a_failed_count_never_fails_the_decision(caplog: pytest.LogCaptureFixture) -> None:
    runtime = _runtime()
    runtime.decisions.pix_volume = _Broken()
    decision = await _decide(runtime, _pix("10.00", subject="subj-synthetic-0001"))
    assert decision["outcome"] in {"allow", "step_up"}
    assert "could not count Pix" in caplog.text


async def test_without_a_counter_a_new_account_goes_to_review() -> None:
    runtime = _runtime()
    runtime.decisions.pix_volume = None
    decision = await _decide(runtime, _pix("10.00"))
    assert decision["reason_codes"][-1] == NEW_ACCOUNT_PIX_VOLUME_UNAVAILABLE
