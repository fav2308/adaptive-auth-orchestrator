"""Challenge persistence against real Postgres (migration 0002)."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.postgres_store import (
    PostgresAuditLog,
    PostgresChallengeStore,
    PostgresDecisionJournal,
)
from orchestrator.domain.audit import DuplicateEntryError, verify_chain
from orchestrator.domain.challenge import (
    DEFAULT_TTL,
    AttemptKind,
    AttemptResult,
    Challenge,
    FactorAttempt,
)
from orchestrator.domain.enums import AssuranceLevel, FactorType, ProviderStatus
from orchestrator.domain.otp_suspension import OtpSuspensionEvent, SuspensionKind
from orchestrator.ports.challenge_store import ChallengeStore
from tests.factories import EVENT_ID, FIXED_NOW, make_context

pytestmark = pytest.mark.integration

CID = UUID("00000000-0000-4000-8000-0000000000c1")
CHALLENGE = Challenge(
    challenge_id=CID,
    event_id=EVENT_ID,
    context=make_context(),
    subject_id="subj-1",
    required_assurance=AssuranceLevel.SUBSTANTIAL,
    initial_factor=FactorType.OTP_WHATSAPP,
    created_at=FIXED_NOW,
    expires_at=FIXED_NOW + DEFAULT_TTL,
)


def _attempt(seq: int, challenge_id: UUID = CID) -> FactorAttempt:
    return FactorAttempt(
        challenge_id=challenge_id,
        seq=seq,
        kind=AttemptKind.DISPATCH,
        factor=FactorType.OTP_WHATSAPP,
        result=AttemptResult.SENT,
        occurred_at=FIXED_NOW + timedelta(seconds=seq),
        provider_reference=f"otp-{seq}",
    )


def _suspension(minute: int, kind: SuspensionKind = SuspensionKind.SUSPENDED) -> OtpSuspensionEvent:
    return OtpSuspensionEvent(
        suspension_event_id=UUID(int=minute, version=4),
        subject_id="subj-1",
        kind=kind,
        challenge_id=CID,
        event_id=EVENT_ID,
        occurred_at=FIXED_NOW + timedelta(minutes=minute),
    )


async def _record(engine: AsyncEngine, **kw: object) -> None:
    await PostgresDecisionJournal(engine).record(
        cost_events=(),
        audit_id=uuid4(),
        audit_type="challenge_dispatch",
        event_id=EVENT_ID,
        payload={},
        timestamp=FIXED_NOW,
        **kw,  # type: ignore[arg-type]
    )


async def test_challenge_and_attempts_round_trip(engine: AsyncEngine) -> None:
    store: ChallengeStore = PostgresChallengeStore(engine)
    await _record(engine, challenge=CHALLENGE)
    await _record(engine, attempts=[_attempt(1), _attempt(2)])
    assert await store.get(CID) == CHALLENGE
    assert list(await store.attempts(CID)) == [_attempt(1), _attempt(2)]
    assert await store.get(uuid4()) is None
    assert await store.attempts(uuid4()) == ()


async def test_attempts_keep_the_provider_call(engine: AsyncEngine) -> None:
    called = _attempt(1).model_copy(
        update={"provider": "otp-sim", "provider_status": ProviderStatus.OK, "latency_ms": 42}
    )
    await _record(engine, challenge=CHALLENGE, attempts=[called])
    assert list(await PostgresChallengeStore(engine).attempts(CID)) == [called]
    with pytest.raises(DBAPIError, match="ck_factor_attempt_provider_call"):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO factor_attempt (challenge_id, seq, kind, factor, result,"
                    " occurred_at, provider) VALUES (:cid, 2, 'dispatch', 'otp_whatsapp',"
                    " 'sent', now(), 'otp-sim')"
                ),
                {"cid": CID},
            )


@pytest.mark.parametrize(
    "kw",
    [
        {"challenge": CHALLENGE},  # duplicate challenge id
        {"attempts": [_attempt(1)]},  # seq taken
        {"attempts": [_attempt(3)]},  # gap
        {"attempts": [_attempt(2), _attempt(2)]},  # duplicate within one write
        {"attempts": [_attempt(1, uuid4())]},  # unknown challenge (foreign key)
    ],
)
async def test_violations_write_nothing(engine: AsyncEngine, kw: dict[str, object]) -> None:
    await _record(engine, challenge=CHALLENGE, attempts=[_attempt(1)])
    with pytest.raises(DuplicateEntryError):
        await _record(engine, **kw)
    assert len(await PostgresChallengeStore(engine).attempts(CID)) == 1
    assert len(await PostgresAuditLog(engine).read()) == 1


async def test_a_new_decision_of_the_same_event_opens_its_own_challenge(
    engine: AsyncEngine,
) -> None:
    store = PostgresChallengeStore(engine)
    second = CHALLENGE.model_copy(update={"challenge_id": uuid4()})
    await _record(engine, challenge=CHALLENGE)
    await _record(engine, challenge=second)  # same event_id, decided again with a new key
    assert await store.get(CID) == CHALLENGE
    assert await store.get(second.challenge_id) == second


async def test_concurrent_attempts_with_same_seq_one_wins(engine: AsyncEngine) -> None:
    await _record(engine, challenge=CHALLENGE)
    results = await asyncio.gather(
        *(_record(engine, attempts=[_attempt(1)]) for _ in range(5)), return_exceptions=True
    )
    assert sum(r is None for r in results) == 1
    assert all(isinstance(r, DuplicateEntryError) for r in results if r is not None)
    assert len(await PostgresChallengeStore(engine).attempts(CID)) == 1
    assert verify_chain(await PostgresAuditLog(engine).read())


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("challenge", "subject_id"),
        ("factor_attempt", "result"),
        ("otp_suspension_event", "kind"),
    ],
)
@pytest.mark.parametrize(
    "statement", ["UPDATE {t} SET {c} = 'x'", "DELETE FROM {t}", "TRUNCATE {t} CASCADE"]
)
async def test_database_enforces_append_only(
    engine: AsyncEngine, table: str, column: str, statement: str
) -> None:
    await _record(engine, challenge=CHALLENGE, attempts=[_attempt(1)], suspension=_suspension(1))
    with pytest.raises(DBAPIError, match="append-only"):
        async with engine.begin() as conn:
            await conn.execute(text(statement.format(t=table, c=column)))


async def test_otp_suspensions_round_trip_in_order(engine: AsyncEngine) -> None:
    """ADR-0027: written with the attempt in one unit; read back oldest first."""
    store = PostgresChallengeStore(engine)
    await _record(engine, challenge=CHALLENGE, suspension=_suspension(5))
    await _record(engine, suspension=_suspension(9, SuspensionKind.RESTORED))
    assert list(await store.otp_suspensions("subj-1")) == [
        _suspension(5),
        _suspension(9, SuspensionKind.RESTORED),
    ]
    assert await store.otp_suspensions("subj-2") == ()
    with pytest.raises(DuplicateEntryError):  # same id: nothing else is written either
        await _record(engine, suspension=_suspension(5))
    assert len(await PostgresAuditLog(engine).read()) == 2


def test_otp_cli_status_and_manual_restore(
    engine: AsyncEngine, database_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0027: only a passed face or an analyst lifts a suspension; the analyst is named."""
    from orchestrator import cli

    asyncio.run(_record(engine, challenge=CHALLENGE, suspension=_suspension(1)))
    url = ["--database-url", database_url]
    capsys.readouterr()
    assert cli.main([*url, "otp", "status", "subj-1"]) == 0
    assert "OTP suspended" in capsys.readouterr().out
    assert cli.main([*url, "otp", "restore", "subj-1", "--by", "analyst-01"]) == 0
    assert "restored for subject subj-1 by analyst-01" in capsys.readouterr().out
    assert cli.main([*url, "otp", "status", "subj-1"]) == 0
    assert "analyst analyst-01" in capsys.readouterr().out
    assert cli.main([*url, "otp", "restore", "subj-1", "--by", "analyst-01"]) == 1
    assert "not suspended" in capsys.readouterr().err


async def test_database_rejects_a_suspension_by_an_analyst(engine: AsyncEngine) -> None:
    await _record(engine, challenge=CHALLENGE)
    with pytest.raises(DBAPIError, match="ck_otp_suspension_cause"):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO otp_suspension_event VALUES "
                    "(gen_random_uuid(), 'subj-1', 'suspended', NULL, 'analyst-01', "
                    "gen_random_uuid(), now())"
                )
            )
