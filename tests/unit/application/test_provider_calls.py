"""Provider calls in the lake (ADR-0030, step 2): one row per call, for SLA measurement."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.policy_registry_memory import (
    POLICIES_DIR,
    InMemoryPolicyRegistry,
    load_policy_file,
)
from orchestrator.application.lake_export import LakeExporter, provider_call_rows
from orchestrator.bootstrap import Runtime, build_runtime
from orchestrator.config import Settings
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.challenge import AttemptKind, AttemptResult, FactorAttempt
from orchestrator.domain.enums import FactorType, ProviderStatus, UseCase
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.sim_check import SimCheckRule
from orchestrator.infra.lake import ParquetLakeSink, open_lake
from tests.factories import FIXED_NOW, make_context, make_event
from tests.lake_helpers import history

POLICY_V3 = load_policy_file(POLICIES_DIR / "policy-v3.toml")
POLICY_V4 = load_policy_file(POLICIES_DIR / "policy-v4.toml")
_SETTINGS = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0, sim_simswap_latency_ms=0)


def _runtime(active: Any = None, shadow: Any = None) -> Runtime:
    if active is None:
        return build_runtime(_SETTINGS)
    return build_runtime(
        _SETTINGS, policies=InMemoryPolicyRegistry(PolicySet(active=active, shadow=shadow))
    )


async def _lake(runtime: Runtime, root: Path) -> Any:
    audit, costs = runtime.inspection.audit, runtime.inspection.costs
    assert isinstance(audit, InMemoryAuditLog)
    assert isinstance(costs, InMemoryCostLedger)
    await LakeExporter(audit=audit, costs=costs, sink=ParquetLakeSink(root)).export()
    return open_lake(root)


def _profile_change(subject: str) -> Any:
    context = make_context(
        consumer_id="registry-app",
        cost_center="CC-2210",
        business_unit="registry",
        use_case=UseCase.PROFILE_CHANGE,
    )
    return make_event(
        use_case=UseCase.PROFILE_CHANGE,
        context=context,
        subject_id=subject,
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
    )


async def test_decisions_and_challenges_give_one_row_per_call(tmp_path: Path) -> None:
    runtime = _runtime()
    await history(runtime, decisions=2)
    lake = await _lake(runtime, tmp_path)
    rows = lake.execute(
        "SELECT source, operation, provider, service, status, cost_center, use_case "
        "FROM provider_calls ORDER BY audit_sequence, called_at, service"
    ).fetchall()
    lookups = [("decision", "lookup", "bureau-sim", "bureau_check", "ok", "CC-4120", "login")]
    lookups.append(("decision", "lookup", "device-sim", "device_lookup", "ok", "CC-4120", "login"))
    assert rows == [
        *lookups * 3,
        ("challenge", "dispatch", "otp-sim", "otp_whatsapp", "ok", "CC-4120", "login"),
        ("challenge", "verify", "otp-sim", "otp_whatsapp", "ok", "CC-4120", "login"),
    ]
    latencies = lake.execute("SELECT min(latency_ms) FROM provider_calls").fetchone()
    assert latencies[0] >= 0
    attempts = lake.execute(
        "SELECT kind, provider, provider_status FROM factor_attempts ORDER BY seq"
    ).fetchall()
    assert attempts == [("dispatch", "otp-sim", "ok"), ("verify", "otp-sim", "ok")]


async def test_sim_check_and_face_enrollment_lookups(tmp_path: Path) -> None:
    """policy-v4 on a SIM-swapped subject: the carrier is asked, then the face enrollment."""
    runtime = _runtime(POLICY_V4)
    await runtime.decisions.decide(_profile_change("subj-demo-sim-swap"))
    lake = await _lake(runtime, tmp_path)
    services = lake.execute(
        "SELECT service, source, cost_center FROM provider_calls ORDER BY service"
    ).fetchall()
    assert services == [
        ("bureau_check", "decision", "CC-2210"),
        ("device_lookup", "decision", "CC-2210"),
        ("face_enrollment", "decision", "CC-2210"),
    ]


async def test_a_lookup_only_the_shadow_made_counts_once(tmp_path: Path) -> None:
    """v3 decides with an OTP; v4 in shadow asks for a face, so it looks the enrollment up."""
    runtime = _runtime(POLICY_V3, POLICY_V4)
    await runtime.decisions.decide(_profile_change("subj-synthetic-0001"))
    lake = await _lake(runtime, tmp_path)
    rows = lake.execute(
        "SELECT service, source FROM provider_calls WHERE service = 'face_enrollment'"
    ).fetchall()
    assert rows == [("face_enrollment", "shadow")]


async def test_a_sim_check_skipped_in_shadow_is_no_call(tmp_path: Path) -> None:
    sim_only = POLICY_V3.model_copy(
        update={"version": "v3-sim", "sim_check": SimCheckRule(max_days=7)}
    )
    runtime = _runtime(POLICY_V3, sim_only)
    await runtime.decisions.decide(_profile_change("subj-demo-sim-swap"))
    lake = await _lake(runtime, tmp_path)
    services = {r[0] for r in lake.execute("SELECT service FROM provider_calls").fetchall()}
    assert services == {"device_lookup", "bureau_check"}


def _entry(kind: str, payload: dict[str, Any]) -> AuditEntry:
    return AuditEntry(
        sequence=1,
        audit_id=uuid4(),
        type=kind,
        event_id=uuid4(),
        payload=payload,
        timestamp=FIXED_NOW,
        hash_prev="0" * 64,
        hash="1" * 64,
    )


def test_rows_from_older_entries() -> None:
    """Challenges audited before ADR-0030 have no context and attempts without a provider."""
    attempt = FactorAttempt(
        challenge_id=UUID(int=7),
        seq=1,
        kind=AttemptKind.DISPATCH,
        factor=FactorType.OTP_SMS,
        result=AttemptResult.SENT,
        occurred_at=FIXED_NOW,
        provider_reference="msg-1",
    )
    assert (
        provider_call_rows(
            _entry("challenge_dispatch", {"attempts": [attempt.model_dump(mode="json")]})
        )
        == []
    )
    called = attempt.model_copy(
        update={"provider": "otp-sim", "provider_status": ProviderStatus.ERROR, "latency_ms": 12}
    )
    (row,) = provider_call_rows(
        _entry("challenge_dispatch", {"attempts": [called.model_dump(mode="json")]})
    )
    assert (row["service"], row["status"], row["latency_ms"], row["cost_center"]) == (
        "otp_sms",
        "error",
        12,
        None,
    )
    assert row["called_at"] == FIXED_NOW.astimezone(UTC)
    assert provider_call_rows(_entry("decision", {"shadow": None, "sim_check": None})) == []
    assert provider_call_rows(_entry("review_verdict", {})) == []


def test_an_attempt_records_its_provider_call_whole() -> None:
    base: dict[str, Any] = {
        "challenge_id": UUID(int=7),
        "seq": 1,
        "kind": AttemptKind.VERIFY,
        "factor": FactorType.FACE_BIOMETRICS,
        "result": AttemptResult.PROVIDER_ERROR,
        "occurred_at": datetime(2026, 12, 17, tzinfo=UTC),
    }
    with pytest.raises(ValidationError, match="go together"):
        FactorAttempt(**base, provider="biometrics-sim")
    with pytest.raises(ValidationError, match="calls no provider"):
        FactorAttempt(
            **{
                **base,
                "kind": AttemptKind.FALLBACK,
                "result": AttemptResult.SWITCHED,
                "provider": "x",
                "provider_status": ProviderStatus.OK,
                "latency_ms": 0,
            }
        )
