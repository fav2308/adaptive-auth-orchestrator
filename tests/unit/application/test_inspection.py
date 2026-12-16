from datetime import UTC, datetime
from uuid import UUID

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.application import inspection as inspection_module
from orchestrator.application.inspection import InspectionService
from tests.factories import EVENT_ID


def _service(audit: InMemoryAuditLog) -> InspectionService:
    return InspectionService(
        audit=audit,
        costs=InMemoryCostLedger(),
        challenges=InMemoryChallengeStore(),
        consumers=synthetic_registry(),
    )


async def test_view_tolerates_partial_payloads() -> None:
    audit = InMemoryAuditLog()
    await audit.append(
        audit_id=UUID(int=1),
        type="decision",
        event_id=EVENT_ID,
        payload={"decision": {"outcome": "allow"}},
        timestamp=datetime(2026, 12, 15, tzinfo=UTC),
    )
    await audit.append(
        audit_id=UUID(int=2),
        type="other",
        event_id=EVENT_ID,
        payload={},
        timestamp=datetime(2026, 12, 15, tzinfo=UTC),
    )
    service = _service(audit)
    [view] = await service.recent_decisions()
    assert view.outcome == "allow"
    assert view.consumer_id == "?"
    assert view.reason_codes == []
    assert len(await service.decision_detail(EVENT_ID)) == 2


async def test_chain_verification_pages_through_all_entries(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(inspection_module, "_VERIFY_PAGE", 2)
    audit = InMemoryAuditLog()
    for i in range(1, 6):
        await audit.append(
            audit_id=UUID(int=i),
            type="decision",
            event_id=EVENT_ID,
            payload={"i": i},
            timestamp=datetime(2026, 12, 15, tzinfo=UTC),
        )
    status = await _service(audit).verify_audit_chain()
    assert status.valid
    assert status.entries == 5
