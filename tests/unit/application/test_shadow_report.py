"""Shadow policy report over the lake (ADR-0029, step 3)."""

import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.application.lake_export import LakeExporter
from orchestrator.application.shadow_report import (
    ShadowCriteria,
    build_report,
    render_markdown,
)
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.cli import main
from orchestrator.config import Settings
from orchestrator.domain.enums import UseCase
from orchestrator.domain.pix_limit import NEW_ACCOUNT_PIX_LIMIT
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.infra.lake import ParquetLakeSink, open_lake
from tests.factories import FIXED_NOW, make_context, make_event

POLICY_V3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
POLICY_V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
CONSUMERS = {
    UseCase.LOGIN: ("cards-app", "CC-4120", "cards"),
    UseCase.PIX: ("pix-app", "CC-3300", "payments"),
    UseCase.PROFILE_CHANGE: ("registry-app", "CC-2210", "registry"),
}


def _runtime(active: Any, shadow: Any, **settings: Any) -> Runtime:
    config = Settings(
        sim_device_latency_ms=0, sim_bureau_latency_ms=0, sim_simswap_latency_ms=0, **settings
    )
    policies = InMemoryPolicyRegistry(PolicySet(active=active, shadow=shadow))
    return build_runtime(config, policies=policies)


def _event(
    use_case: UseCase, subject: str = "subj-synthetic-0001", value: str | None = None
) -> Any:
    consumer, cost_center, unit = CONSUMERS[use_case]
    context = make_context(
        consumer_id=consumer, cost_center=cost_center, business_unit=unit, use_case=use_case
    )
    return make_event(
        use_case=use_case,
        context=context,
        subject_id=subject,
        value_brl=Decimal(value) if value else None,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


async def _at(runtime: Runtime, day: float, event: Any) -> None:
    runtime.decisions.clock = lambda: FIXED_NOW + timedelta(days=day)
    await runtime.decisions.decide(event)


async def _export(runtime: Runtime, root: Path) -> None:
    audit, costs = runtime.inspection.audit, runtime.inspection.costs
    assert isinstance(audit, InMemoryAuditLog)
    assert isinstance(costs, InMemoryCostLedger)
    await LakeExporter(audit=audit, costs=costs, sink=ParquetLakeSink(root)).export()


async def _v4_over_v3(root: Path, days: int = 15) -> None:
    """Two weeks of v3 active and v4 in shadow: logins, profile changes, a mule's Pix."""
    runtime = _runtime(POLICY_V3, POLICY_V4)
    for day in range(days):
        await _at(runtime, day, _event(UseCase.LOGIN))
        await _at(runtime, day + 0.1, _event(UseCase.PROFILE_CHANGE))
    mule = "subj-demo-new-account"
    await _at(runtime, 1.2, _event(UseCase.PIX, mule, "2000.00"))
    await _at(runtime, 1.3, _event(UseCase.PIX, mule, "1500.00"))  # held in shadow
    await _at(runtime, 2.2, _event(UseCase.PROFILE_CHANGE, "subj-demo-no-face"))  # review
    await _export(runtime, root)


async def test_report_of_v4_in_shadow_against_v3(tmp_path: Path) -> None:
    await _v4_over_v3(tmp_path)
    report = build_report(open_lake(tmp_path), ShadowCriteria(review_capacity_per_day=5))

    assert report.shadow_version == "policy-v4"
    assert report.active_versions == ["policy-v3"]
    assert report.decisions == 33
    assert report.days == pytest.approx(14.1)
    lines = {u.use_case: u for u in report.by_use_case}
    assert lines["login"].kinds["none"] == 15
    assert lines["profile_change"].kinds["stricter"] == 16  # face (high) or review
    assert lines["pix"].kinds["stricter"] == 1
    assert report.kinds["more_permissive"] == 0
    assert report.added_reviews == 2
    assert report.added_reviews_by_reason == {NEW_ACCOUNT_PIX_LIMIT: 1, "FACE_NOT_ENROLLED": 1}
    assert report.added_reviews_peak_day == 1
    assert report.error_rate == 0
    # Face costs more than the WhatsApp OTP it replaces on profile change.
    assert report.shadow_factor_cost_brl > report.active_factor_cost_brl
    assert report.latency_p95_ms < 300
    assert report.promotable
    assert [c.name for c in report.criteria] == [
        "days_in_shadow",
        "review_capacity",
        "p95_latency",
        "no_more_permissive",
        "shadow_error_rate",
    ]

    text = render_markdown(report)
    assert "# Shadow report: policy-v4" in text
    assert "**Meets every criterion.**" in text
    assert "| profile_change | 16 |" in text


async def test_failed_criteria(tmp_path: Path) -> None:
    await _v4_over_v3(tmp_path, days=3)
    tight = ShadowCriteria(review_capacity_per_day=0, max_p95_latency_ms=1)
    report = build_report(open_lake(tmp_path), tight)
    failed = {c.name for c in report.criteria if not c.passed}
    assert {"days_in_shadow", "review_capacity"} <= failed
    assert not report.promotable
    assert "**Not ready to promote**" in render_markdown(report)


async def test_a_more_permissive_shadow_fails_and_lists_the_events(tmp_path: Path) -> None:
    """v3 in shadow of v4: an OTP where v4 asks for a face is a more permissive decision."""
    runtime = _runtime(POLICY_V4, POLICY_V3)
    event = _event(UseCase.PROFILE_CHANGE)
    await _at(runtime, 0, event)
    await _export(runtime, tmp_path)
    report = build_report(open_lake(tmp_path), ShadowCriteria(review_capacity_per_day=5))
    assert report.kinds["more_permissive"] == 1
    assert report.more_permissive_examples == [str(event.event_id)]
    assert not next(c for c in report.criteria if c.name == "no_more_permissive").passed
    assert str(event.event_id) in render_markdown(report)


async def test_shadow_errors_count_against_the_error_rate(tmp_path: Path) -> None:
    runtime = _runtime(POLICY_V3, POLICY_V4, shadow_timeout_ms=10)

    async def slow(event: Any) -> Any:
        await asyncio.sleep(1)

    runtime.decisions.enricher.face_enrollment = slow  # type: ignore[method-assign]
    await _at(runtime, 0, _event(UseCase.PROFILE_CHANGE))
    await _at(runtime, 0.5, _event(UseCase.LOGIN))
    await _export(runtime, tmp_path)
    report = build_report(open_lake(tmp_path), ShadowCriteria(review_capacity_per_day=5))
    assert report.errors == {"TimeoutError": 1}
    assert report.error_rate == Decimal("0.5")
    assert report.kinds["error"] == 1
    assert not next(c for c in report.criteria if c.name == "shadow_error_rate").passed
    assert "- TimeoutError: 1" in render_markdown(report)


async def test_a_version_or_a_shadow_that_is_not_in_the_lake(tmp_path: Path) -> None:
    await _v4_over_v3(tmp_path, days=1)
    with pytest.raises(ValueError, match="no decision shadowed by 'policy-v9'"):
        build_report(open_lake(tmp_path), ShadowCriteria(review_capacity_per_day=5), "policy-v9")

    plain = tmp_path / "plain"
    runtime = _runtime(POLICY_V3, None)
    await _at(runtime, 0, _event(UseCase.LOGIN))
    await _export(runtime, plain)
    with pytest.raises(ValueError, match="no decision with a shadow policy"):
        build_report(open_lake(plain), ShadowCriteria(review_capacity_per_day=5))


def test_criteria_bounds() -> None:
    with pytest.raises(ValueError, match="review_capacity_per_day"):
        ShadowCriteria(review_capacity_per_day=-1)
    with pytest.raises(ValueError, match="max_error_rate"):
        ShadowCriteria(review_capacity_per_day=1, max_error_rate=Decimal("1.5"))


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = tmp_path / "lake"
    asyncio.run(_v4_over_v3(lake))
    out = tmp_path / "report.json"
    code = main(
        [
            "policies",
            "shadow-report",
            "--lake",
            str(lake),
            "--review-capacity",
            "5",
            "--json",
            str(out),
        ]
    )
    assert code == 0
    assert "# Shadow report: policy-v4" in capsys.readouterr().out
    data = json.loads(out.read_text())
    assert data["added_reviews"] == 2
    assert data["criteria"][0]["name"] == "days_in_shadow"

    code = main(
        ["policies", "shadow-report", "--lake", str(lake), "--review-capacity", "5",
         "--version", "policy-v9"]
    )  # fmt: skip
    assert code == 1
    assert "no decision shadowed" in capsys.readouterr().err
