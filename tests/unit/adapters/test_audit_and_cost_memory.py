import asyncio
from decimal import Decimal
from uuid import UUID

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.enums import CostCategory
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.cost_ledger import CostLedger
from tests.factories import EVENT_ID, FIXED_NOW, make_context

OTHER_EVENT = UUID(int=99)


async def _append(log: AuditLog, i: int, event_id: UUID = EVENT_ID) -> None:
    await log.append(
        audit_id=UUID(int=i),
        type="decision",
        event_id=event_id,
        payload={"i": i},
        timestamp=FIXED_NOW,
    )


async def test_audit_log_chains_entries() -> None:
    log = InMemoryAuditLog()
    for i in range(1, 4):
        await _append(log, i)
    entries = await log.read()
    assert [e.sequence for e in entries] == [1, 2, 3]
    assert verify_chain(entries)
    assert entries[1].hash_prev == entries[0].hash


async def test_audit_log_concurrent_appends_keep_chain_valid() -> None:
    log = InMemoryAuditLog()
    await asyncio.gather(*(_append(log, i) for i in range(1, 51)))
    assert verify_chain(await log.read())


async def test_audit_log_rejects_duplicate_id() -> None:
    log = InMemoryAuditLog()
    await _append(log, 1)
    with pytest.raises(DuplicateEntryError):
        await _append(log, 1)
    assert len(await log.read()) == 1


async def test_audit_log_queries() -> None:
    log = InMemoryAuditLog()
    await _append(log, 1)
    await _append(log, 2, OTHER_EVENT)
    await _append(log, 3)
    assert [e.sequence for e in await log.for_event(EVENT_ID)] == [1, 3]
    assert [e.sequence for e in await log.read(from_sequence=2, limit=1)] == [2]
    assert [e.sequence for e in await log.read(from_sequence=0)] == [1, 2, 3]


def test_memory_audit_log_has_no_mutation_api() -> None:
    for name in ("update", "delete", "remove", "clear"):
        assert not hasattr(InMemoryAuditLog, name)
        assert not hasattr(InMemoryCostLedger, name)


def _cost(i: int, event_id: UUID = EVENT_ID) -> CostEvent:
    return CostEvent(
        cost_event_id=UUID(int=i),
        context=make_context(),
        category=CostCategory.ENRICHMENT,
        item="device_lookup",
        provider="device-sim",
        unit_cost_brl=Decimal("0.08"),
        cost_brl=Decimal("0.08"),
        price_version="synthetic-2026-12",
        triggered_by_event_id=event_id,
        timestamp=FIXED_NOW,
    )


async def test_cost_ledger_appends_and_queries_by_event() -> None:
    ledger: CostLedger = InMemoryCostLedger()
    await ledger.append([_cost(1), _cost(2, OTHER_EVENT)])
    await ledger.append([_cost(3)])
    assert [c.cost_event_id.int for c in await ledger.for_event(EVENT_ID)] == [1, 3]


async def test_cost_ledger_batch_is_all_or_nothing() -> None:
    ledger = InMemoryCostLedger()
    await ledger.append([_cost(1)])
    with pytest.raises(DuplicateEntryError):
        await ledger.append([_cost(2), _cost(1)])
    with pytest.raises(DuplicateEntryError):
        await ledger.append([_cost(4), _cost(4)])
    assert [c.cost_event_id.int for c in await ledger.for_event(EVENT_ID)] == [1]


async def test_ledger_spend_per_month_and_alerts() -> None:
    from datetime import UTC, datetime
    from decimal import Decimal
    from uuid import uuid4

    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
    from orchestrator.domain.audit import DuplicateEntryError
    from orchestrator.domain.budget import BudgetAlert
    from orchestrator.domain.cost import CostEvent
    from orchestrator.domain.enums import CostCategory
    from tests.factories import EVENT_ID, make_context

    def cost(at: datetime, cc: str) -> CostEvent:
        return CostEvent(
            cost_event_id=uuid4(),
            context=make_context(cost_center=cc),
            category=CostCategory.ENRICHMENT,
            item="bureau_check",
            provider="bureau-sim",
            unit_cost_brl=Decimal("1.5"),
            cost_brl=Decimal("1.5"),
            price_version="v",
            triggered_by_event_id=EVENT_ID,
            timestamp=at,
        )

    dec, nov = datetime(2026, 12, 10, tzinfo=UTC), datetime(2026, 11, 10, tzinfo=UTC)
    ledger = InMemoryCostLedger()
    await ledger.append(
        [cost(dec, "CC-2"), cost(dec, "CC-1"), cost(dec, "CC-1"), cost(nov, "CC-1")]
    )
    assert await ledger.spend_by_cost_center("2026-12") == {
        "CC-1": Decimal(3),
        "CC-2": Decimal("1.5"),
    }
    assert ledger.spent("CC-1", "2026-11") == Decimal("1.5")

    alert = BudgetAlert(
        alert_id=uuid4(),
        cost_center="CC-1",
        period="2026-12",
        threshold_pct=80,
        budget_brl=Decimal(3),
        spent_brl=Decimal(3),
        triggered_by_event_id=EVENT_ID,
        raised_at=dec,
    )
    ledger.append_alerts([alert])
    assert ledger.raised() == {("CC-1", "2026-12", 80)}
    with pytest.raises(DuplicateEntryError):
        ledger.append_alerts([alert.model_copy(update={"alert_id": uuid4()})])
    assert await ledger.budget_alerts("2026-11") == ()
    assert await ledger.budget_alerts() == (alert,)


async def test_cost_ledger_by_ids_skips_unknown_ids() -> None:
    from uuid import uuid4

    from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
    from tests.lake_helpers import history, runtime_with

    runtime = runtime_with()
    await history(runtime, decisions=0)
    ledger = runtime.showback.costs
    assert isinstance(ledger, InMemoryCostLedger)
    entry = (await runtime.inspection.audit.read())[0]
    ids = [UUID(str(i)) for i in entry.payload["cost_event_ids"]]  # type: ignore[union-attr]
    found = await ledger.by_ids([*ids, uuid4()])
    assert sorted(e.cost_event_id for e in found) == sorted(ids)
