"""Port: records the facts of one decision or challenge step as one atomic unit."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from pydantic import JsonValue

from orchestrator.domain.audit import AuditEntry
from orchestrator.domain.challenge import Challenge, FactorAttempt
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.otp_suspension import OtpSuspensionEvent


class DecisionJournal(Protocol):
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
        """Append everything atomically (all or nothing).

        With ``budgets`` (monthly budget per cost center), the cost events are checked against
        the month-to-date spend in the same unit of work: events over budget are flagged,
        alerts crossed are stored, and the audit payload gets a ``budget`` section.

        Facts: cost events, the audit entry, and optionally a new challenge, challenge
        attempts and an OTP suspension event (ADR-0027). Raises ``DuplicateEntryError`` if an id
        or an attempt ``seq`` is taken.
        """
        ...
