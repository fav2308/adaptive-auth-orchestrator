from datetime import timedelta
from uuid import UUID

import pytest

from orchestrator.adapters.audit_log_memory import InMemoryAuditLog
from orchestrator.adapters.challenge_store_memory import InMemoryChallengeStore
from orchestrator.adapters.cost_ledger_memory import InMemoryCostLedger
from orchestrator.adapters.decision_journal_memory import InMemoryDecisionJournal
from orchestrator.domain.audit import DuplicateEntryError
from orchestrator.domain.challenge import (
    DEFAULT_TTL,
    AttemptKind,
    AttemptResult,
    Challenge,
    FactorAttempt,
)
from orchestrator.domain.enums import AssuranceLevel, FactorType
from orchestrator.ports.challenge_store import ChallengeStore
from tests.factories import EVENT_ID, FIXED_NOW, make_context

CID = UUID("00000000-0000-4000-8000-0000000000c1")
CHALLENGE = Challenge(
    challenge_id=CID,
    event_id=EVENT_ID,
    context=make_context(),
    subject_id="subj-1",
    required_assurance=AssuranceLevel.LOW,
    initial_factor=FactorType.TRANSACTIONAL_PASSWORD,
    created_at=FIXED_NOW,
    expires_at=FIXED_NOW + DEFAULT_TTL,
)


def _attempt(seq: int, challenge_id: UUID = CID) -> FactorAttempt:
    return FactorAttempt(
        challenge_id=challenge_id,
        seq=seq,
        kind=AttemptKind.VERIFY,
        factor=FactorType.TRANSACTIONAL_PASSWORD,
        result=AttemptResult.REJECTED,
        occurred_at=FIXED_NOW + timedelta(seconds=seq),
    )


async def _record(journal: InMemoryDecisionJournal, **kw: object) -> None:
    await journal.record(
        cost_events=(),
        audit_id=UUID(int=len(await journal.audit.read()) + 1),
        audit_type="challenge_verify",
        event_id=EVENT_ID,
        payload={},
        timestamp=FIXED_NOW,
        **kw,  # type: ignore[arg-type]
    )


async def test_journal_stores_challenge_and_attempts_in_order() -> None:
    store = InMemoryChallengeStore()
    journal = InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger(), store)
    reader: ChallengeStore = store
    await _record(journal, challenge=CHALLENGE, attempts=[_attempt(1)])
    await _record(journal, attempts=[_attempt(2), _attempt(3)])
    assert await reader.get(CID) == CHALLENGE
    assert [a.seq for a in await reader.attempts(CID)] == [1, 2, 3]
    assert await reader.get(UUID(int=9)) is None
    assert await reader.attempts(UUID(int=9)) == ()
    assert len(await journal.audit.read()) == 2


@pytest.mark.parametrize(
    "kw",
    [
        {"challenge": CHALLENGE},  # duplicate challenge
        {"attempts": [_attempt(1)]},  # seq already taken (concurrent writer)
        {"attempts": [_attempt(3)]},  # gap
        {"attempts": [_attempt(2), _attempt(2)]},  # duplicate in the same write
        {"attempts": [_attempt(1, UUID(int=9))]},  # unknown challenge
    ],
)
async def test_append_only_violations_write_nothing(kw: dict[str, object]) -> None:
    journal = InMemoryDecisionJournal(InMemoryAuditLog(), InMemoryCostLedger())
    await _record(journal, challenge=CHALLENGE, attempts=[_attempt(1)])
    with pytest.raises(DuplicateEntryError):
        await _record(journal, **kw)
    assert len(await journal.challenges.attempts(CID)) == 1
    assert len(await journal.audit.read()) == 1
