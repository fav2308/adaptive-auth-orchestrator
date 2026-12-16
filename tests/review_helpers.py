"""An in-memory orchestrator with manual-review cases, for case-review tests. SYNTHETIC."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from orchestrator.adapters.agent_store_memory import InMemoryAgentStore
from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.consumer_registry_memory import synthetic_registry
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.adapters.llm_fake import FakeLlm
from orchestrator.adapters.price_catalog_memory import synthetic_price_catalog
from orchestrator.adapters.review_store_memory import InMemoryReviewStore
from orchestrator.agents.case_review import CaseReviewService
from orchestrator.agents.runtime import AgentRunner
from orchestrator.agents.tools import AgentTool
from orchestrator.application.llm_gateway import LlmGateway
from orchestrator.bootstrap import build_runtime
from orchestrator.config import Settings
from orchestrator.domain.enums import UseCase
from tests.factories import make_context, make_event

SETTINGS = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)
CREDIT = make_context(use_case=UseCase.CREDIT_REQUEST)


class ReviewEnv:
    def __init__(self, llm: FakeLlm | None, tools: dict[str, AgentTool] | None = None) -> None:
        self.llm = llm
        self.audit, self.costs = InMemoryAuditLog(), InMemoryCostLedger()
        journal = InMemoryDecisionJournal(self.audit, self.costs)
        stores = (self.audit, self.costs, journal, InMemoryChallengeStore())
        self.runtime = build_runtime(SETTINGS, stores=stores)
        self.agents = InMemoryAgentStore(self.audit)
        self.reviews = InMemoryReviewStore(self.audit)
        consumers = synthetic_registry()
        runner = None
        if llm is not None:
            gateway = LlmGateway(
                client=llm,
                consumers=consumers,
                prices=synthetic_price_catalog(),
                journal=journal,
            )
            runner = AgentRunner(gateway=gateway, store=self.agents, tools=tools or {})
        self.service = CaseReviewService(
            audit=self.audit,
            reviews=self.reviews,
            store=self.agents,
            consumers=consumers,
            runner=runner,
        )

    async def decide(self, event_id: UUID | None = None, **overrides: Any) -> tuple[UUID, str]:
        """A credit request; with the defaults (emulator + fraud flag) it is manual_review."""
        data: dict[str, Any] = {
            "context": CREDIT,
            "use_case": UseCase.CREDIT_REQUEST,
            "subject_id": "subj-demo-fraud-flag",
            "device_id": "dev-demo-emulator",
        }
        data.update(overrides)
        event = make_event(event_id=event_id or uuid4(), idempotency_key=str(uuid4()), **data)
        response: Any = (await self.runtime.decisions.decide(event)).response
        return event.event_id, response["outcome"]


__all__ = ["Path", "ReviewEnv"]
