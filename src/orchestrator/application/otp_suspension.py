"""Manual side of the OTP suspension (ADR-0027): read a subject's state, lift it after analysis.

A suspension never expires. Besides a passed face challenge, only an analyst can lift it, after
a manual analysis; the restoration is written append-only with an ``otp_restore`` audit entry
in one unit, and names the analyst.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import JsonValue

from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.domain.otp_suspension import (
    OtpSuspensionEvent,
    SuspensionKind,
    is_suspended,
)
from orchestrator.ports.challenge_store import OtpSuspensionStore
from orchestrator.ports.decision_journal import DecisionJournal

#: Audit type of a manual restoration.
OTP_RESTORE_AUDIT_TYPE = "otp_restore"


class NotSuspendedError(Exception):
    """The subject's OTP is not suspended: there is nothing to restore."""


@dataclass
class OtpSuspensionService:
    suspensions: OtpSuspensionStore
    journal: DecisionJournal
    clock: Clock = utc_now
    id_factory: IdFactory = new_id

    async def history(self, subject_id: str) -> Sequence[OtpSuspensionEvent]:
        """The subject's suspension events, oldest first; the last one is the state."""
        return await self.suspensions.otp_suspensions(subject_id)

    async def restore(self, subject_id: str, *, reviewer: str) -> OtpSuspensionEvent:
        """Lift the subject's suspension after a manual analysis. Raises NotSuspendedError."""
        if not is_suspended(await self.suspensions.otp_suspensions(subject_id)):
            msg = f"OTP is not suspended for subject {subject_id}"
            raise NotSuspendedError(msg)
        now = self.clock()
        audit_id = self.id_factory()
        event = OtpSuspensionEvent(
            suspension_event_id=self.id_factory(),
            subject_id=subject_id,
            kind=SuspensionKind.RESTORED,
            reviewer=reviewer,
            event_id=audit_id,
            occurred_at=now,
        )
        payload: dict[str, JsonValue] = {
            "subject_id": subject_id,
            "suspension_event_id": str(event.suspension_event_id),
            "otp_suspension": event.kind.value,
            "reviewer": reviewer,
            "reason_codes": ["OTP_RESTORED_BY_ANALYST"],
        }
        await self.journal.record(
            cost_events=(),
            audit_id=audit_id,
            audit_type=OTP_RESTORE_AUDIT_TYPE,
            event_id=audit_id,
            payload=payload,
            timestamp=now,
            suspension=event,
        )
        return event
