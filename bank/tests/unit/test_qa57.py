"""QA 5.7: the app's Pix retry rule relies on "a 422 INVALID_APP_SIGNALS proves the key booked
nothing" (ADR-0052, 5.7 notes). These tests check that premise at the bank. SYNTHETIC data."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest

import bank_sim.application.money as money
from tests.conftest import Bank, make_bank
from tests.fake_orchestrator import FakeOrchestrator
from tests.helpers import balance, bound_session, signals


@pytest.fixture
def mem_bank(fake: FakeOrchestrator) -> Iterator[Bank]:
    yield from make_bank(fake)


def _body(bank: Bank, amount: str) -> dict[str, Any]:
    return {
        "key": "+5511555000999",
        "amount_brl": amount,
        "app_signals": signals(
            bank.clock.now,
            typing={
                "field": "pix_amount",
                "sample_size": 4,
                "interval_mean_ms": 200,
                "interval_stdev_ms": 50,
                "pasted": False,
            },
        ),
    }


def test_a_fresh_422_invalid_app_signals_books_nothing(mem_bank: Bank) -> None:
    """The app's rule holds on the normal path: a stale first try is refused before any
    decision or booking, and a resend without signals under a new key books once."""
    _, token = bound_session(mem_bank)
    start = balance(mem_bank, token)
    body = _body(mem_bank, "10.00")
    mem_bank.clock.now += timedelta(minutes=6)  # signals older than MAX_AGE (5 min)
    refused = mem_bank.post("/v1/pix", body, token=token)
    assert (refused.status_code, refused.json()["error"]) == (422, "INVALID_APP_SIGNALS")
    assert balance(mem_bank, token) == start
    mem_bank.fake.plan("allow")
    resent = mem_bank.post(
        "/v1/pix", {k: v for k, v in body.items() if k != "app_signals"}, token=token
    )
    assert resent.json()["status"] == "completed"


def test_a_booked_pix_whose_answer_failed_is_replayed_not_refused(
    mem_bank: Bank, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, token = bound_session(mem_bank)
    start = balance(mem_bank, token)
    real = money.log_event  # type: ignore[attr-defined]
    calls = {"n": 0}

    async def flaky(*args: Any, **kwargs: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("audit write failed after the booking")
        await real(*args, **kwargs)

    monkeypatch.setattr(money, "log_event", flaky)
    key = str(uuid4())
    body = _body(mem_bank, "100.00")
    mem_bank.fake.plan("allow")
    with pytest.raises(RuntimeError):
        mem_bank.post("/v1/pix", body, token=token, key=key)
    booked = balance(mem_bank, token)
    assert booked != start  # the first try booked the Pix before failing

    # "Tentar de novo" a few minutes later: same key, same bytes (the app's rule).
    mem_bank.clock.now += timedelta(minutes=6)
    again = mem_bank.post("/v1/pix", body, token=token, key=key)
    # What the app then does on 422: a new key without signals -> a second Pix.
    if again.status_code == 422 and again.json()["error"] == "INVALID_APP_SIGNALS":
        mem_bank.fake.plan("allow")
        rest = {k: v for k, v in body.items() if k != "app_signals"}
        mem_bank.post("/v1/pix", rest, token=token)
    assert again.status_code == 200, again.text
    assert balance(mem_bank, token) == booked


def test_a_booked_credit_whose_answer_failed_is_replayed_not_refused(
    mem_bank: Bank, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same for credit: the retry answers from the booking (the limit already counts it)."""
    _, token = bound_session(mem_bank)
    real = money.log_event  # type: ignore[attr-defined]
    calls = {"n": 0}

    async def flaky(*args: Any, **kwargs: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("audit write failed after the booking")
        await real(*args, **kwargs)

    monkeypatch.setattr(money, "log_event", flaky)
    key = str(uuid4())
    body = {
        "amount_brl": "30000.00",
        "installments": 12,
        "app_signals": signals(mem_bank.clock.now),
    }
    mem_bank.fake.plan("allow")
    with pytest.raises(RuntimeError):
        mem_bank.post("/v1/credit/requests", body, token=token, key=key)
    booked = balance(mem_bank, token)
    mem_bank.clock.now += timedelta(minutes=6)
    again = mem_bank.post("/v1/credit/requests", body, token=token, key=key)
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "completed"
    assert balance(mem_bank, token) == booked
