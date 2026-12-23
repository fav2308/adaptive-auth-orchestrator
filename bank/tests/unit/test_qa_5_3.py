"""QA of step 5.3 (Orla bank backend). SYNTHETIC data only.

Strict ``xfail`` marks a confirmed bug: the test states the expected behaviour and must start
passing (and then lose its mark) when the product code is fixed.
"""

import asyncio
from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from typing import Any
from uuid import uuid4

import httpx
import pytest

from bank_sim.adapters.orchestrator_http import HttpOrchestrator
from bank_sim.application.core import BankContext
from bank_sim.domain.ids import event_id_for
from bank_sim.main import create_app
from tests.conftest import DATABASE_URL, Bank, Clock, _postgres_store, make_bank, settings_for_tests
from tests.fake_orchestrator import API_KEY, FakeOrchestrator
from tests.helpers import (
    GEOHASH_SP,
    WIFI_HASH,
    Install,
    attempt,
    balance,
    bind,
    bound_session,
    login,
    pix,
    signals,
)

# --- Device credential --------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 M1: the bank stores exactly the value the app sends at login "
    "(SHA-256 of the secret), so a database leak is a reusable device credential",
)
def test_the_stored_device_credential_is_not_what_the_app_sends_at_login(bank: Bank) -> None:
    install, _ = bound_session(bank)
    stored = [
        b.secret_sha256
        for b in asyncio.run(bank.store.bindings(1))
        if b.install_id == install.install_id
    ]
    assert stored and stored[0] != install.digest


# --- Pix daily limit ----------------------------------------------------------------------


@pytest.fixture
def small_limits(fake: FakeOrchestrator, store_kind: str) -> Iterator[Bank]:
    tight = Decimal("1000.00")
    yield from make_bank(
        fake,
        store_kind,
        pix_day_per_pix_brl=tight,
        pix_day_per_day_brl=tight,
        pix_night_per_pix_brl=tight,
        pix_night_per_day_brl=tight,
    )


@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 M2: a step-up Pix reserves nothing and the limit is not checked again "
    "when its challenge passes, so step-up Pix together exceed the daily limit",
)
def test_step_up_pix_together_cannot_exceed_the_daily_limit(small_limits: Bank) -> None:
    bank = small_limits
    _, token = bound_session(bank)
    start = Decimal(balance(bank, token))
    challenges = []
    for _ in range(2):
        bank.fake.plan("step_up", "transactional_password", ["HIGH_VALUE"])
        answer = pix(bank, token, "700.00").json()
        assert answer["status"] == "challenge_required"
        challenges.append(answer["challenge"]["challenge_id"])
    for cid in challenges:
        attempt(bank, cid, "transactional_password", "2468", token)
    spent = start - Decimal(balance(bank, token))
    assert spent <= Decimal("1000.00"), f"R$ {spent} left today, limit R$ 1000.00"


# --- Fail closed on a malformed decision --------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=KeyError,
    reason="QA 5.3 m1: an unknown outcome raises KeyError (500) after the operation was "
    "recorded, instead of a clean deny; the key is then stuck (see the next test)",
)
def test_an_unknown_outcome_is_a_clean_deny(bank: Bank) -> None:
    _, token = bound_session(bank)
    before = balance(bank, token)
    bank.fake.plan("ALLOW")
    answer = pix(bank, token, "100.00")
    assert answer.status_code == 200 and answer.json()["status"] == "denied"
    assert balance(bank, token) == before


def test_an_unknown_login_outcome_never_opens_a_session(bank: Bank) -> None:
    install, _ = bound_session(bank)
    bank.fake.plan("allow ")
    # A 500 today (QA 5.3 m1): closed, since no token is ever answered, but not a clean 503.
    with pytest.raises(KeyError):
        login(bank, install)


# --- A crash after booking ------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 M3: if anything fails after the operation is booked, the record is "
    "aborted and every retry with the same key hits ConflictError (500) forever; the "
    "customer never learns that the Pix went out",
)
def test_a_retry_after_a_crash_past_the_booking_replays_once(
    bank: Bank, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, token = bound_session(bank)
    before = Decimal(balance(bank, token))
    calls = {"n": 0}
    original = bank.store.add_event_log

    async def flaky(entry: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("simulated crash after booking")
        await original(entry)

    monkeypatch.setattr(bank.store, "add_event_log", flaky)
    key = str(uuid4())
    with pytest.raises(RuntimeError):
        pix(bank, token, "100.00", idem=key)
    # Never a double debit, whatever happens to the retry.
    assert Decimal(balance(bank, token)) == before - Decimal("100.00")
    retry = pix(bank, token, "100.00", idem=key)
    assert retry.status_code == 200 and retry.json()["status"] == "completed"
    assert Decimal(balance(bank, token)) == before - Decimal("100.00")


# --- Logout idempotency ---------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 m2: logout demands an Idempotency-Key but records nothing; a retry with "
    "the same key answers 401 instead of replaying the 204",
)
def test_a_logout_retry_with_the_same_key_replays(bank: Bank) -> None:
    _, token = bound_session(bank)
    key = str(uuid4())
    assert bank.post("/v1/sessions/logout", token=token, key=key).status_code == 204
    assert bank.post("/v1/sessions/logout", token=token, key=key).status_code == 204


# --- Privacy, idempotency wiring, demo -------------------------------------------------------


def test_app_signals_are_forwarded_with_the_key_and_never_kept(bank: Bank) -> None:
    install, token = bound_session(bank)
    key = str(uuid4())
    sent = {
        "handle": "marina",
        "password": "2468",
        "install_id": str(install.install_id),
        "device_secret_sha256": install.digest,
        "app_signals": signals(bank.clock.now),
    }
    assert bank.post("/v1/sessions", sent, key=key).status_code == 200
    request = bank.fake.requests[-1]
    assert request.headers["Idempotency-Key"] == key
    body = bank.fake.decision_bodies[-1]
    assert body["event_id"] == str(event_id_for(key))
    assert body["app_signals"]["geo"]["geohash"] == GEOHASH_SP
    assert pix(bank, token, "10.00").status_code == 200
    # Nothing the store keeps carries a signal value (geohash, wifi hash, cadence).
    dump = _store_dump(bank)
    for value in (GEOHASH_SP, WIFI_HASH, "interval_mean_ms", "app_signals"):
        assert value not in dump, value


def _store_dump(bank: Bank) -> str:
    store: Any = bank.store
    if hasattr(store, "_engine"):
        return asyncio.run(_postgres_dump(store))
    return repr(vars(store))


async def _postgres_dump(store: Any) -> str:
    from sqlalchemy import text

    tables = [
        "bank_customer",
        "bank_binding",
        "bank_session",
        "bank_operation",
        "bank_pending",
        "bank_ledger_entry",
        "bank_login_record",
        "bank_event_log",
        "bank_idempotency",
    ]
    out: list[str] = []
    async with store._engine.connect() as conn:
        for table in tables:
            rows = await conn.execute(text(f"SELECT * FROM {table}"))  # noqa: S608 - fixed names
            out.extend(repr(tuple(r)) for r in rows)
    return "\n".join(out)


def test_another_customer_cannot_read_an_operation(bank: Bank) -> None:
    _, marina = bound_session(bank)
    _, joao = bound_session(bank, "joao")
    op = pix(bank, marina, "10.00").json()["operation"]["operation_id"]
    assert bank.get(f"/v1/pix/{op}", token=joao).status_code == 404
    assert bank.get(f"/v1/credit/requests/{op}", token=joao).status_code == 404
    assert bank.get(f"/v1/pix/{op}", token=marina).status_code == 200


def test_a_bind_flow_token_cannot_relay_another_bind(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    first = bind(bank, Install()).json()
    bank.fake.plan("step_up", "face_biometrics")
    second = bind(bank, Install(), "joao").json()
    cid = second["challenge"]["challenge_id"]
    assert bank.get(f"/v1/challenges/{cid}", token=first["flow_token"]).status_code == 404
    hijack = attempt(bank, cid, "face_biometrics", "capture-demo-ok", first["flow_token"])
    assert hijack.status_code == 404


def test_without_demo_mode_no_otp_code_is_exposed(fake: FakeOrchestrator, store_kind: str) -> None:
    for bank in make_bank(fake, store_kind, demo=False):
        install, _ = bound_session(bank)
        bank.fake.plan("step_up", "otp_sms")
        answer = login(bank, install).json()
        assert answer["challenge"]["demo_otp_code"] is None
        cid = answer["challenge"]["challenge_id"]
        flow = answer["flow_token"]
        assert bank.get(f"/v1/challenges/{cid}", token=flow).json()["demo_otp_code"] is None
        sent = bank.post(f"/v1/challenges/{cid}/dispatch", token=flow).json()
        assert sent["challenge"]["demo_otp_code"] is None
        assert bank.get("/v1/demo").status_code == 404
        assert bank.get("/v1/demo/events").status_code == 404


def test_reason_codes_never_reach_the_app(bank: Bank) -> None:
    install, token = bound_session(bank)
    bank.fake.plan("deny", codes=["DEVICE_EMULATOR", "SIM_SWAP_RECENT"])
    denied = login(bank, install)
    bank.fake.plan("manual_review", codes=["PIX_NEW_ACCOUNT_LIMIT"])
    held = pix(bank, token, "100.00")
    for answer in (denied, held):
        assert "DEVICE_EMULATOR" not in answer.text
        assert "SIM_SWAP" not in answer.text and "PIX_NEW_ACCOUNT" not in answer.text
        assert "score" not in answer.json()


# --- Concurrency (Postgres: real suspension points) ------------------------------------------

needs_postgres = pytest.mark.skipif(DATABASE_URL is None, reason="BANK_TEST_DATABASE_URL not set")


@pytest.fixture
async def async_bank() -> AsyncIterator[tuple[httpx.AsyncClient, FakeOrchestrator, Clock]]:
    settings = settings_for_tests()
    store = await _postgres_store(settings)
    fake = FakeOrchestrator()
    app = create_app(settings, store=store, orchestrator=HttpOrchestrator(fake.client(), API_KEY))
    clock = Clock()
    app.state.ctx = BankContext(
        settings=settings,
        store=store,
        orchestrator=HttpOrchestrator(fake.client(), API_KEY),
        clock=clock,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://bank.test") as client:
        yield client, fake, clock
    await store.close()  # type: ignore[attr-defined]


async def _abind(client: httpx.AsyncClient, clock: Clock) -> tuple[Install, str]:
    install = Install()
    body = {
        "handle": "marina",
        "password": "2468",
        "install_id": str(install.install_id),
        "device_secret": install.secret,
        "app_signals": signals(clock.now),
    }
    answer = await client.post("/v1/bindings", json=body, headers={"Idempotency-Key": str(uuid4())})
    assert answer.status_code == 200, answer.text
    return install, answer.json()["session"]["token"]


@needs_postgres
async def test_the_same_pix_sent_twice_at_once_debits_once(
    async_bank: tuple[httpx.AsyncClient, FakeOrchestrator, Clock],
) -> None:
    client, _, clock = async_bank
    _, token = await _abind(client, clock)
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}
    body = {"key": "+5511555000999", "amount_brl": "100.00"}
    answers = await asyncio.gather(
        *(client.post("/v1/pix", json=body, headers=headers) for _ in range(5))
    )
    assert {a.status_code for a in answers} <= {200, 409}
    me = await client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["balance_brl"] == "12400.00"


@needs_postgres
async def test_concurrent_pix_never_overdraw(
    async_bank: tuple[httpx.AsyncClient, FakeOrchestrator, Clock],
) -> None:
    client, _, clock = async_bank
    _, token = await _abind(client, clock)
    auth = {"Authorization": f"Bearer {token}"}
    body = {"key": "+5511555000999", "amount_brl": "4500.00"}
    answers = await asyncio.gather(
        *(
            client.post("/v1/pix", json=body, headers={**auth, "Idempotency-Key": str(uuid4())})
            for _ in range(4)
        )
    )
    completed = [a for a in answers if a.json().get("status") == "completed"]
    assert len(completed) == 2  # 12 500.00 covers two of 4 500.00
    me = await client.get("/v1/me", headers=auth)
    assert Decimal(me.json()["balance_brl"]) >= 0


@needs_postgres
@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 M2: the daily Pix limit is read before the decision and outside the "
    "customer lock, so concurrent Pix each pass it",
)
async def test_concurrent_pix_cannot_exceed_the_daily_limit(
    async_bank: tuple[httpx.AsyncClient, FakeOrchestrator, Clock],
) -> None:
    client, _, clock = async_bank
    _, token = await _abind(client, clock)
    auth = {"Authorization": f"Bearer {token}"}
    # Per-day limit R$ 20 000.00; give the account the money first (credit, allowed).
    for _ in range(4):
        loan = await client.post(
            "/v1/credit/requests",
            json={"amount_brl": "5000.00", "installments": 12},
            headers={**auth, "Idempotency-Key": str(uuid4())},
        )
        assert loan.json()["status"] == "completed"
    body = {"key": "+5511555000999", "amount_brl": "5000.00"}
    answers = await asyncio.gather(
        *(
            client.post("/v1/pix", json=body, headers={**auth, "Idempotency-Key": str(uuid4())})
            for _ in range(6)
        )
    )
    completed = [a for a in answers if a.json().get("status") == "completed"]
    assert len(completed) <= 4, f"{len(completed)} x R$ 5 000.00 sent today"


@needs_postgres
@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 M4: the lock is read before the (slow) argon2 check and the counter "
    "only after it, so concurrent guesses all get a verdict",
)
async def test_concurrent_wrong_passwords_get_at_most_the_allowed_guesses(
    async_bank: tuple[httpx.AsyncClient, FakeOrchestrator, Clock],
) -> None:
    client, _, clock = async_bank
    install, _ = await _abind(client, clock)

    def guess(password: str) -> Any:
        body = {
            "handle": "marina",
            "password": password,
            "install_id": str(install.install_id),
            "device_secret_sha256": install.digest,
        }
        return client.post("/v1/sessions", json=body, headers={"Idempotency-Key": str(uuid4())})

    answers = await asyncio.gather(*(guess(f"{n:04d}") for n in range(1000, 1012)))
    judged = [a for a in answers if a.json().get("error") == "INVALID_CREDENTIALS"]
    assert len(judged) <= 2, f"{len(judged)} wrong guesses judged, lock after 3"


# --- why_category priority (ADR-0052 5.3 notes) ----------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="QA 5.3 m3: the 5.3 notes rank protection_mode (floor, fraud) first, but fraud "
    "and floor codes are not in its set, so another code present wins",
)
def test_fraud_and_floor_codes_outrank_the_other_categories() -> None:
    from bank_sim.domain.why import WhyCategory, why_category

    assert why_category(["FRAUD_FLAGS", "LOCATION_MISMATCH"]) is WhyCategory.PROTECTION_MODE
    assert why_category(["DEVICE_EMULATOR", "HIGH_VALUE"]) is WhyCategory.PROTECTION_MODE
    assert why_category(["SECURITY_FLOOR_DENY", "DEVICE_NEW"]) is WhyCategory.PROTECTION_MODE
