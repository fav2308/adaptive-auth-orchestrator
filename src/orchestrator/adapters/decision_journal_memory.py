"""In-memory decision journal over the in-memory audit log and cost ledger.

Not durable and only atomic as far as a single process goes; the Postgres adapter is the
production implementation.
"""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import JsonValue

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.budget_log import log_alerts
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.application.clock import new_id
from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.budget import BudgetAlert, apply_budgets, budget_audit, budget_period
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.otp_suspension import OtpSuspensionEvent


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
        budgets: Mapping[str, Decimal | None] | None = None,
        suspension: OtpSuspensionEvent | None = None,
    ) -> AuditEntry:
        async with self._lock:
            self.challenges.check_writable(challenge, attempts, suspension)
            alerts: tuple[BudgetAlert, ...] = ()
            if budgets is not None:
                spent = {
                    key: self.costs.spent(*key)
                    for key in {
                        (e.context.cost_center, budget_period(e.timestamp)) for e in cost_events
                    }
                }
                cost_events, alerts = apply_budgets(
                    cost_events, budgets, spent, self.costs.raised(), new_id, timestamp
                )
                payload = {**payload, "budget": budget_audit(cost_events, alerts)}
            await self.costs.append(cost_events)
            self.costs.append_alerts(alerts)
            self.challenges.write(challenge, attempts, suspension)
            entry = await self.audit.append(
                audit_id=audit_id,
                type=audit_type,
                event_id=event_id,
                payload=payload,
                timestamp=timestamp,
            )
        log_alerts(alerts)
        return entry
