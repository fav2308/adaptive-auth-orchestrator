"""Fixes of the QA findings on 5.3 beyond QA's own tests (ADR-0052, 5.3 notes)."""

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from bank_sim.domain.ids import credential_hmac, sha256_hex
from bank_sim.domain.models import PendingStatus
from tests.conftest import Bank, make_bank
from tests.fake_orchestrator import FakeOrchestrator
from tests.helpers import Install, attempt, balance, bind, bound_session, login, pix


def _pending(bank: Bank, challenge_id: str) -> Any:
    return asyncio.run(bank.store.pending_by_challenge(UUID(challenge_id)))


# --- M1 ------------------------------------------------------------------------------------


def test_the_stored_credential_is_an_hmac_and_the_pending_copy_is_cleared(bank: Bank) -> None:
    install = Install()
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, install).json()
    cid, flow = answer["challenge"]["challenge_id"], answer["flow_token"]
    held = _pending(bank, cid).credential_hmac
    key = bank.client.app.state.ctx.settings.device_key.get_secret_value().encode()  # type: ignore[attr-defined]
    assert held == credential_hmac(key, install.digest) != install.digest
    done = attempt(bank, cid, "face_biometrics", "capture-demo-ok", flow).json()
    assert done["status"] == "completed"
    finished = _pending(bank, cid)
    assert finished.status is PendingStatus.COMPLETED and finished.credential_hmac is None
    assert login(bank, install).json()["status"] == "completed"


def test_a_failed_bind_clears_the_held_credential(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, Install()).json()
    cid, flow = answer["challenge"]["challenge_id"], answer["flow_token"]
    for _ in range(3):
        attempt(bank, cid, "face_biometrics", "capture-demo-spoof", flow)
    assert _pending(bank, cid).credential_hmac is None


# --- M2 ------------------------------------------------------------------------------------


@pytest.fixture
def tight(fake: FakeOrchestrator, store_kind: str) -> Iterator[Bank]:
    limit = Decimal("1000.00")
    yield from make_bank(
        fake,
        store_kind,
        pix_day_per_pix_brl=limit,
        pix_day_per_day_brl=limit,
        pix_night_per_pix_brl=limit,
        pix_night_per_day_brl=limit,
    )


def test_a_step_up_pix_over_todays_limit_at_booking_is_denied(tight: Bank) -> None:
    bank = tight
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "transactional_password")
    held = pix(bank, token, "700.00").json()
    assert pix(bank, token, "600.00").json()["status"] == "completed"
    done = attempt(bank, held["challenge"]["challenge_id"], "transactional_password", "2468", token)
    assert done.json()["status"] == "denied"
    assert done.json()["operation"]["result"] == "limit_exceeded"
    assert balance(bank, token) == "11900.00"


def test_a_held_pix_counts_and_its_release_is_not_counted_twice(tight: Bank) -> None:
    bank = tight
    _, token = bound_session(bank)
    bank.fake.plan("manual_review")
    held = pix(bank, token, "600.00").json()
    assert held["status"] == "in_review"
    bank.fake.reviews[UUID(bank.fake.decision_bodies[-1]["event_id"])] = "released"
    op = held["operation"]["operation_id"]
    assert bank.get(f"/v1/pix/{op}", token=token).json()["status"] == "completed"
    assert pix(bank, token, "400.00").json()["status"] == "completed"
    assert pix(bank, token, "0.01").json()["error"] == "PIX_LIMIT_EXCEEDED"


# --- M3 ------------------------------------------------------------------------------------


def test_a_step_up_retry_after_a_crash_answers_the_same_challenge(
    bank: Bank, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, token = bound_session(bank)
    original = bank.store.create_pending
    calls = {"n": 0}

    async def flaky(pending: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("simulated crash before the pending row")
        await original(pending)

    monkeypatch.setattr(bank.store, "create_pending", flaky)
    bank.fake.plan("step_up", "transactional_password")
    key = str(uuid4())
    with pytest.raises(RuntimeError):
        pix(bank, token, "100.00", idem=key)
    retry = pix(bank, token, "100.00", idem=key).json()
    assert retry["status"] == "challenge_required"
    cid = retry["challenge"]["challenge_id"]
    done = attempt(bank, cid, "transactional_password", "2468", token).json()
    assert done["status"] == "completed"
    assert balance(bank, token) == "12400.00"


# --- M4 ------------------------------------------------------------------------------------


def test_a_correct_password_resets_the_count_and_an_expired_lock_starts_over(bank: Bank) -> None:
    install, _ = bound_session(bank)
    assert login(bank, install, password="0000").json()["remaining_attempts"] == 2
    assert login(bank, install).json()["status"] == "completed"
    assert login(bank, install, password="0000").json()["remaining_attempts"] == 2
    login(bank, install, password="0000")
    assert login(bank, install, password="0000").status_code == 423
    bank.clock.now += timedelta(minutes=16)
    assert login(bank, install, password="0000").json()["remaining_attempts"] == 2


# --- m4 ------------------------------------------------------------------------------------


def test_a_challenge_review_without_an_orchestrator_case_ends_denied(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "otp_whatsapp")
    body = {"amount_brl": "1000.00", "installments": 12}
    answer = bank.post("/v1/credit/requests", body, token=token).json()
    cid = answer["challenge"]["challenge_id"]
    for _ in range(3):
        last = attempt(bank, cid, "otp_whatsapp", "999999", token).json()
    assert last["status"] == "in_review"
    op = last["operation"]["operation_id"]
    final = bank.get(f"/v1/credit/requests/{op}", token=token).json()
    assert final["status"] == "denied" and final["result"] == "not_reviewed"
    assert balance(bank, token) == "12500.00"


def test_a_decision_review_waits_for_its_case(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("manual_review")
    body = {"amount_brl": "1000.00", "installments": 12}
    op = bank.post("/v1/credit/requests", body, token=token).json()["operation"]["operation_id"]
    assert bank.get(f"/v1/credit/requests/{op}", token=token).json()["status"] == "in_review"


# --- m6 ------------------------------------------------------------------------------------


def test_the_pickers_exist_only_in_demo_mode(fake: FakeOrchestrator) -> None:
    for bank in make_bank(fake, demo=False):
        assert bank.get("/v1/customers").status_code == 404
        assert bank.get("/v1/onboarding/identities").status_code == 404


# --- m7 ------------------------------------------------------------------------------------


def test_a_session_ends_after_its_absolute_lifetime(bank: Bank) -> None:
    _, token = bound_session(bank)
    start = bank.clock.now
    while bank.clock.now - start < timedelta(hours=12):
        bank.clock.now += timedelta(minutes=9)
        if bank.clock.now - start <= timedelta(hours=12):
            assert bank.get("/v1/me", token=token).status_code == 200
    bank.clock.now += timedelta(minutes=1)
    expired = bank.get("/v1/me", token=token)
    assert expired.status_code == 401 and expired.json()["error"] == "SESSION_EXPIRED"


def test_a_login_replay_after_logout_is_refused(bank: Bank) -> None:
    install, _ = bound_session(bank)
    key = str(uuid4())
    first = login(bank, install, idem=key).json()
    token = first["session"]["token"]
    assert bank.post("/v1/sessions/logout", token=token).status_code == 204
    replay = login(bank, install, idem=key)
    assert replay.status_code == 401 and replay.json()["error"] == "SESSION_EXPIRED"
    assert token not in replay.text


def test_a_live_login_replay_still_answers_the_token(bank: Bank) -> None:
    install, _ = bound_session(bank)
    key = str(uuid4())
    token = login(bank, install, idem=key).json()["session"]["token"]
    replay = login(bank, install, idem=key)
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json()["session"]["token"] == token
    assert asyncio.run(bank.store.session(sha256_hex(token))) is not None


def test_logout_needs_a_token(bank: Bank) -> None:
    assert bank.post("/v1/sessions/logout").status_code == 401
    assert bank.post("/v1/sessions/logout", token="x" * 43).status_code == 401


async def test_a_takeover_refreshes_the_claim() -> None:
    from datetime import UTC, datetime

    from bank_sim.adapters.memory_store import MemoryStore

    store = MemoryStore()
    t0 = datetime(2026, 12, 23, tzinfo=UTC)
    await store.idempotency_begin("s", "k", "f", t0, 30)
    t1 = t0 + timedelta(seconds=31)
    taken, owned = await store.idempotency_begin("s", "k", "f", t1, 30)
    assert owned and taken.started_at == t0 and taken.claimed_at == t1
    _, again = await store.idempotency_begin("s", "k", "f", t1 + timedelta(seconds=5), 30)
    assert not again


# --- m5 (PM, 2026-12-23): outstanding credit reduces the available limit ------------------


def _credit(bank: Bank, token: str, amount: str) -> Any:
    body = {"amount_brl": amount, "installments": 12}
    return bank.post("/v1/credit/requests", body, token=token)


def test_outstanding_credit_reduces_the_offer_and_refuses_above_it(bank: Bank) -> None:
    _, token = bound_session(bank, "pedro")  # limit 5,000.00
    assert bank.get("/v1/credit/offer", token=token).json()["limit_brl"] == "5000.00"
    assert _credit(bank, token, "3000.00").json()["status"] == "completed"
    assert bank.get("/v1/credit/offer", token=token).json()["limit_brl"] == "2000.00"
    over = _credit(bank, token, "2000.01")
    assert over.status_code == 422 and over.json()["error"] == "CREDIT_OUT_OF_RANGE"
    sim = bank.post(
        "/v1/credit/simulations", {"amount_brl": "2000.01", "installments": 12}, token=token
    )
    assert sim.status_code == 422
    assert _credit(bank, token, "2000.00").json()["status"] == "completed"
    assert bank.get("/v1/credit/offer", token=token).json()["limit_brl"] == "0.00"


def test_a_step_up_credit_rechecks_the_limit_when_its_challenge_passes(bank: Bank) -> None:
    _, token = bound_session(bank, "pedro")
    bank.fake.plan("step_up", "otp_whatsapp")
    held = _credit(bank, token, "4000.00").json()
    assert _credit(bank, token, "3000.00").json()["status"] == "completed"
    done = attempt(bank, held["challenge"]["challenge_id"], "otp_whatsapp", "123456", token)
    assert done.json()["status"] == "denied"
    assert done.json()["operation"]["result"] == "limit_exceeded"
    assert balance(bank, token) == "3750.00"


def test_a_released_credit_review_rechecks_the_limit(bank: Bank) -> None:
    _, token = bound_session(bank, "pedro")
    bank.fake.plan("manual_review")
    held = _credit(bank, token, "4000.00").json()
    event = UUID(bank.fake.decision_bodies[-1]["event_id"])
    assert _credit(bank, token, "3000.00").json()["status"] == "completed"
    bank.fake.reviews[event] = "released"
    op = held["operation"]["operation_id"]
    final = bank.get(f"/v1/credit/requests/{op}", token=token).json()
    assert final["status"] == "denied" and final["result"] == "limit_exceeded"
    assert balance(bank, token) == "3750.00"
