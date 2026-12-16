"""LLM calls billed and audited in Postgres (ADR-0018), with the scripted fake model."""

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresCostLedger,
    PostgresDecisionJournal,
)
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.domain.audit import verify_chain
from orchestrator.domain.enums import CostCategory
from tests.factories import EVENT_ID
from tests.unit.application.test_llm_gateway import REQUEST, RISK

pytestmark = pytest.mark.integration


async def test_llm_cost_and_audit_persist(engine: AsyncEngine) -> None:
    gateway = LlmGateway(
        client=FakeLlm(),
        consumers=synthetic_registry(),
        prices=synthetic_price_catalog(),
        journal=PostgresDecisionJournal(engine),
    )
    await gateway.complete(RISK, REQUEST, about_event_id=EVENT_ID)
    events = await PostgresCostLedger(engine).for_event(EVENT_ID)
    assert {e.category for e in events} == {CostCategory.LLM}
    assert {e.context.cost_center for e in events} == {"CC-9100"}
    audit = PostgresAuditLog(engine)
    (entry,) = await audit.for_event(EVENT_ID)
    payload: Any = entry.payload
    assert entry.type == "llm_call"
    assert {str(e.cost_event_id) for e in events} == set(payload["cost_event_ids"])
    assert verify_chain(await audit.read())
