"""In-memory decision journal over the in-memory audit log and cost ledger.

Not durable and only atomic as far as a single process goes; the Postgres adapter is the
production implementation.
"""

import asyncio
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from pydantic import JsonValue

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.cost import CostEvent


class InMemoryDecisionJournal:
    def __init__(
        self,
        audit: InMemoryAuditLog,
        costs: InMemoryCostLedger,
        challenges: InMemoryChallengeStore | None = None,
    ) -> None:
        self.audit = audit
        self.costs = costs
        self.challenges = challenges or InMemoryChallengeStore()
        self._lock = asyncio.Lock()

    async def record(
        self,
        *,
        cost_events: Sequence[CostEvent],
        audit_id: UUID,
        audit_type: str,
        event_id: UUID,
        payload: dict[str, JsonValue],
        timestamp: datetime,
        challenge: Challenge | None = None,
        attempts: Sequence[FactorAttempt] = (),
    ) -> AuditEntry:
        async with self._lock:
            self.challenges.check_writable(challenge, attempts)
            await self.costs.append(cost_events)
            self.challenges.write(challenge, attempts)
            return await self.audit.append(
                audit_id=audit_id,
                type=audit_type,
                event_id=event_id,
                payload=payload,
                timestamp=timestamp,
            )
