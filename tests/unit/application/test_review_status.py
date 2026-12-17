"""Status, expiry, queue order and late verdicts of held Pix (ADR-0034, step 2)."""

import asyncio
import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.review_store_memory import InMemoryReviewStore
from orchestrator.agents.case_review import CaseReviewService
from orchestrator.agents.explainer import DecisionNotFoundError
from orchestrator.application.lake_export import LakeExporter
from orchestrator.application.review_status import (
    REVIEW_EXPIRED,
    ReviewStatusService,
    expiry_id,
)
from orchestrator.bootstrap import Runtime
from orchestrator.cli_review import format_case, format_verdict
from orchestrator.domain.enums import UseCase
from orchestrator.domain.pix_review import (
    PIX_REVIEW_EXPIRED,
    ReviewStatus,
    is_late,
    recorded_deadline,
    review_status,
)
from orchestrator.domain.review import Verdict
from orchestrator.infra.lake import ParquetLakeSink, open_lake
from orchestrator.main import create_app
from tests.factories import make_event
from tests.review_helpers import CREDIT
from tests.unit.api.test_decisions_api import _auth
from tests.unit.application.test_pix_limit import _decide, _pix, _runtime

DAY = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)  # 09:00 in Brasília: 30 minutes
DUE = DAY + timedelta(minutes=30)


# -- domain ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("verdict", "decided_at", "now", "expected"),
    [
        (None, None, DUE, ReviewStatus.PENDING),  # due at, not past, the deadline
        (None, None, DUE + timedelta(seconds=1), ReviewStatus.EXPIRED),
        (Verdict.LEGITIMATE, DUE, DUE + timedelta(hours=1), ReviewStatus.RELEASED),
        (Verdict.FRAUD, DAY, DAY, ReviewStatus.DENIED),
        (Verdict.INCONCLUSIVE, DAY, DAY, ReviewStatus.DENIED),
        # A late verdict is recorded but does not change the outcome (decision D).
        (Verdict.LEGITIMATE, DUE + timedelta(seconds=1), DUE + timedelta(hours=1), "expired"),
        (Verdict.FRAUD, DUE + timedelta(minutes=5), DUE + timedelta(hours=1), "expired"),
    ],
)
def test_status_is_derived(
    verdict: Verdict | None, decided_at: datetime | None, now: datetime, expected: str
) -> None:
    assert review_status(DUE, verdict, decided_at, now) == expected


def test_without_a_deadline_a_case_waits_for_its_verdict() -> None:
    later = DAY + timedelta(days=30)
    assert review_status(None, None, None, later) is ReviewStatus.PENDING
    assert review_status(None, Verdict.LEGITIMATE, later, later) is ReviewStatus.RELEASED
    assert not is_late(None, later)
    assert is_late(DUE, DUE + timedelta(seconds=1))
    assert not is_late(DUE, DUE)


def test_recorded_deadline() -> None:
    assert recorded_deadline({"review_deadline": DUE.isoformat()}) == DUE
    assert recorded_deadline({"review_deadline": None}) is None
    assert recorded_deadline({}) is None


# -- service --------------------------------------------------------------------------------
def _at(runtime: Runtime, now: datetime) -> Runtime:
    assert runtime.reviews is not None
    decisions = dataclasses.replace(runtime.decisions, clock=lambda: now)
    reviews = dataclasses.replace(runtime.reviews, clock=lambda: now)
    return dataclasses.replace(runtime, decisions=decisions, reviews=reviews)


def _status(runtime: Runtime) -> ReviewStatusService:
    assert runtime.reviews is not None
    return runtime.reviews


def _reviewer(runtime: Runtime, now: datetime) -> CaseReviewService:
    audit = runtime.inspection.audit
    assert isinstance(audit, InMemoryAuditLog)
    return CaseReviewService(
        audit=audit,
        reviews=InMemoryReviewStore(audit),
        store=InMemoryAgentStore(audit),
        consumers=synthetic_registry(),
        clock=lambda: now,
    )


async def _hold(runtime: Runtime, now: datetime = DAY, *, first: bool = True) -> UUID:
    """A Pix held for review at ``now``: the account is over its 24h limit (after a first
    Pix of R$ 2,000 when ``first``)."""
    runtime = _at(runtime, now)
    if first:
        await _decide(runtime, _pix("2000.00"))
    event = _pix("1500.00")
    assert (await _decide(runtime, event))["outcome"] == "manual_review"
    return UUID(str(event.event_id))


async def _expiries(runtime: Runtime, event_id: UUID) -> list[Any]:
    entries = await runtime.inspection.audit.for_event(event_id)
    return [e for e in entries if e.type == REVIEW_EXPIRED]


async def test_pending_until_the_deadline() -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    view = await _status(_at(runtime, DUE)).status("pix-app", event_id)
    assert view.status is ReviewStatus.PENDING
    assert view.review_deadline == DUE
    assert (view.reason_code, view.verdict, view.late) == (None, None, False)
    assert await _expiries(runtime, event_id) == []


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [(Verdict.LEGITIMATE, ReviewStatus.RELEASED), (Verdict.FRAUD, ReviewStatus.DENIED)],
)
async def test_a_verdict_on_time_decides(verdict: Verdict, expected: ReviewStatus) -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    at = DAY + timedelta(minutes=10)
    recorded = await _reviewer(runtime, at).decide(event_id, verdict, reviewer="analyst-01")
    assert not recorded.late
    view = await _status(_at(runtime, DUE + timedelta(hours=2))).status("pix-app", event_id)
    assert view.status is expected
    assert (view.verdict, view.verdict_at, view.late) == (verdict, at, False)
    assert await _expiries(runtime, event_id) == []


async def test_no_verdict_by_the_deadline_expires_once() -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    later = _at(runtime, DUE + timedelta(minutes=1))
    view = await _status(later).status("pix-app", event_id)
    assert view.status is ReviewStatus.EXPIRED
    assert view.reason_code == PIX_REVIEW_EXPIRED
    (expiry,) = await _expiries(runtime, event_id)
    assert expiry.audit_id == expiry_id(view.decision_audit_id)
    assert expiry.payload == {
        "decision_audit_id": str(view.decision_audit_id),
        "review_deadline": DUE.isoformat(),
        "outcome": "deny",
        "reason_code": PIX_REVIEW_EXPIRED,
    }
    assert expiry.timestamp == DUE + timedelta(minutes=1)
    # Later reads, also concurrent ones, record nothing more.
    await asyncio.gather(*(_status(later).status("pix-app", event_id) for _ in range(3)))
    assert len(await _expiries(runtime, event_id)) == 1


async def test_concurrent_first_reads_record_the_expiry_once() -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    later = _at(runtime, DUE + timedelta(minutes=1))
    views = await asyncio.gather(*(_status(later).status("pix-app", event_id) for _ in range(3)))
    assert {v.status for v in views} == {ReviewStatus.EXPIRED}
    assert len(await _expiries(runtime, event_id)) == 1


async def test_a_late_verdict_is_recorded_but_the_pix_stays_denied() -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    at = DUE + timedelta(minutes=5)
    recorded = await _reviewer(runtime, at).decide(
        event_id, Verdict.LEGITIMATE, reviewer="analyst-01"
    )
    assert recorded.late
    assert format_verdict(recorded).endswith("after the deadline: the held Pix stays denied")
    view = await _status(_at(runtime, at)).status("pix-app", event_id)
    assert view.status is ReviewStatus.EXPIRED
    assert (view.verdict, view.late) == (Verdict.LEGITIMATE, True)
    assert len(await _expiries(runtime, event_id)) == 1


async def test_only_the_owner_sees_a_case_held_for_review() -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    service = _status(_at(runtime, DAY))
    with pytest.raises(DecisionNotFoundError):
        await service.status("cards-app", event_id)
    with pytest.raises(DecisionNotFoundError):
        await service.status("pix-app", uuid4())
    allowed = _pix("10.00", subject="subj-synthetic-0001")
    await _decide(_at(runtime, DAY), allowed)
    with pytest.raises(DecisionNotFoundError, match="not sent to manual review"):
        await service.status("pix-app", allowed.event_id)


async def _credit_review(runtime: Runtime) -> UUID:
    event = make_event(
        event_id=uuid4(),
        idempotency_key=str(uuid4()),
        context=CREDIT,
        use_case=UseCase.CREDIT_REQUEST,
        subject_id="subj-demo-fraud-flag",
        device_id="dev-demo-emulator",
    )
    assert (await _decide(_at(runtime, DAY), event))["outcome"] == "manual_review"
    return UUID(str(event.event_id))


async def test_a_case_with_no_deadline_never_expires() -> None:
    runtime = _runtime()
    event_id = await _credit_review(runtime)
    view = await _status(_at(runtime, DAY + timedelta(days=7))).status(CREDIT.consumer_id, event_id)
    assert (view.status, view.review_deadline) == (ReviewStatus.PENDING, None)


# -- queue ----------------------------------------------------------------------------------
async def test_the_queue_puts_live_deadlines_first() -> None:
    runtime = _runtime()
    expired = await _hold(runtime, DAY - timedelta(hours=5))  # 04:00: due in 60 minutes
    credit = await _credit_review(runtime)  # no deadline
    far = await _hold(runtime, DAY + timedelta(minutes=5), first=False)  # due 09:35
    near = await _hold(runtime, DAY, first=False)  # due 09:30, decided after `far`
    queue = await _reviewer(runtime, DAY + timedelta(minutes=10)).queue()
    assert [c.event_id for c in queue] == [near, far, expired, credit]
    assert queue[0].review_deadline == DUE
    assert queue[3].review_deadline is None
    assert format_case(queue[0]).endswith(f"\tdue={DUE.isoformat()}")
    assert "due=" not in format_case(queue[3])


# -- API ------------------------------------------------------------------------------------
def test_endpoint() -> None:
    runtime = _runtime()
    event_id = asyncio.run(_hold(runtime))
    client = TestClient(create_app(_at(runtime, DAY)))
    url = f"/v1/decisions/{event_id}/review"
    response = client.get(url, headers=_auth("pix-app"))
    assert response.status_code == 200
    assert response.json() == {
        "event_id": str(event_id),
        "decision_audit_id": response.json()["decision_audit_id"],
        "status": "pending",
        "review_deadline": DUE.isoformat(),
        "reason_code": None,
        "verdict": None,
        "verdict_at": None,
        "late": False,
    }
    assert client.get(url).status_code == 401
    other = client.get(url, headers=_auth("cards-app"))
    assert (other.status_code, other.json()["error"]) == (404, "DECISION_NOT_FOUND")

    expired = TestClient(create_app(_at(runtime, DUE + timedelta(minutes=1))))
    data = expired.get(url, headers=_auth("pix-app")).json()
    assert (data["status"], data["reason_code"]) == ("expired", PIX_REVIEW_EXPIRED)


def test_endpoint_without_a_review_store_is_503() -> None:
    runtime = dataclasses.replace(_runtime(), reviews=None)
    response = TestClient(create_app(runtime)).get(
        f"/v1/decisions/{uuid4()}/review", headers=_auth("pix-app")
    )
    assert (response.status_code, response.json()["error"]) == (503, "REVIEW_STATUS_UNAVAILABLE")


# -- inspection and lake --------------------------------------------------------------------
async def test_inspect_shows_the_deadline() -> None:
    runtime = _runtime()
    event_id = await _hold(runtime)
    views = {v.event_id: v for v in await runtime.inspection.recent_decisions()}
    assert views[str(event_id)].review_deadline == DUE.isoformat()
    assert [v.review_deadline for k, v in views.items() if k != str(event_id)] == [None]


async def test_late_verdicts_reach_the_lake(tmp_path: Path) -> None:
    runtime = _runtime()
    on_time = await _hold(runtime)
    late = await _hold(runtime, first=False)
    await _reviewer(runtime, DAY).decide(on_time, Verdict.FRAUD, reviewer="analyst-01")
    await _reviewer(runtime, DUE + timedelta(minutes=1)).decide(
        late, Verdict.LEGITIMATE, reviewer="analyst-01"
    )
    audit, costs = runtime.inspection.audit, runtime.inspection.costs
    assert isinstance(audit, InMemoryAuditLog)
    assert isinstance(costs, InMemoryCostLedger)
    await LakeExporter(audit, costs, ParquetLakeSink(tmp_path)).export()
    rows = open_lake(tmp_path).execute("SELECT event_id, late FROM review_verdicts").fetchall()
    assert sorted(rows) == sorted([(str(on_time), False), (str(late), True)])
