"""Pix and credit through the API: the ledger moves only on allow or a passed challenge."""

from datetime import timedelta
from uuid import uuid4

from tests.conftest import Bank
from tests.helpers import attempt, balance, bound_session, pix, signals


def test_pix_allowed_debits_once_and_replays(bank: Bank) -> None:
    _, token = bound_session(bank)
    assert balance(bank, token) == "12500.00"
    idem_key = str(uuid4())
    first = pix(bank, token, "150.00", idem=idem_key)
    body = first.json()
    assert body["status"] == "completed" and body["why_category"] is None
    assert body["operation"]["amount_brl"] == "150.00"
    assert body["operation"]["details"]["recipient_bank"] == "Banco Exemplo 001"
    sent = bank.fake.decision_bodies[-1]
    assert sent["use_case"] == "pix" and sent["value_brl"] == "150.00"
    again = pix(bank, token, "150.00", idem=idem_key)
    assert again.headers["Idempotent-Replayed"] == "true"
    assert balance(bank, token) == "12350.00"
    reused = pix(bank, token, "151.00", idem=idem_key)
    assert reused.status_code == 422 and reused.json()["error"] == "IDEMPOTENCY_KEY_REUSED"
    statement = bank.get("/v1/me/statement", token=token).json()
    assert [line["kind"] for line in statement["lines"]][:2] == ["pix_out", "opening_credit"]
    assert statement["operations"][0]["status"] == "completed"


def test_pix_step_up_books_only_after_the_challenge(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "transactional_password", ["HIGH_VALUE"])
    answer = pix(bank, token, "1000.00").json()
    assert answer["status"] == "challenge_required"
    assert answer["why_category"] == "high_value"
    assert answer["operation"]["status"] == "awaiting_challenge"
    assert answer["flow_token"] is None
    assert balance(bank, token) == "12500.00"
    cid = answer["challenge"]["challenge_id"]
    view = bank.get(f"/v1/challenges/{cid}", token=token).json()
    assert view["factor"] == "transactional_password" and view["demo_otp_code"] is None
    done = attempt(bank, cid, "transactional_password", "2468", token).json()
    assert done["status"] == "completed"
    assert done["operation"]["status"] == "completed"
    assert balance(bank, token) == "11500.00"
    assert (
        bank.get(f"/v1/pix/{answer['operation']['operation_id']}", token=token).json()["status"]
        == "completed"
    )


def test_pix_challenge_failure_moves_no_money(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "transactional_password")
    answer = pix(bank, token, "500.00").json()
    cid = answer["challenge"]["challenge_id"]
    for _ in range(3):
        last = attempt(bank, cid, "transactional_password", "0000", token).json()
    assert last["status"] == "denied"
    assert last["operation"]["status"] == "denied"
    assert balance(bank, token) == "12500.00"


def test_a_passed_challenge_with_the_balance_gone_is_denied(bank: Bank) -> None:
    _, token = bound_session(bank, "pedro")  # 750.00
    bank.fake.plan("step_up", "transactional_password")
    held = pix(bank, token, "700.00").json()
    assert pix(bank, token, "100.00").json()["status"] == "completed"
    done = attempt(bank, held["challenge"]["challenge_id"], "transactional_password", "2468", token)
    assert done.json()["status"] == "denied"
    assert done.json()["operation"]["result"] == "insufficient_funds"
    assert balance(bank, token) == "650.00"


def test_pix_deny_and_unreachable_are_denied_never_queued(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("deny", codes=["SECURITY_FLOOR_DENY"])
    denied = pix(bank, token).json()
    assert denied["status"] == "denied" and denied["why_category"] == "protection_mode"
    bank.fake.down = True
    down = pix(bank, token)
    assert down.status_code == 200
    assert down.json()["status"] == "denied"
    assert down.json()["why_category"] == "protection_mode"
    bank.fake.down = False
    bank.fake.reject = (403, "CONSUMER_INACTIVE")
    assert pix(bank, token).json()["status"] == "denied"
    bank.fake.reject = (422, "SOMETHING_ELSE")
    assert pix(bank, token).json()["status"] == "denied"
    bank.fake.reject = None
    assert balance(bank, token) == "12500.00"
    events = bank.get("/v1/demo/events", token=token).json()
    assert events[0]["outcome"] == "unavailable"


def test_a_floor_only_pix_gets_the_neutral_security_floor_category(bank: Bank) -> None:
    """ADR-0052 5.7 Q9: ``SECURITY_FLOOR_APPLIED`` alone is routine, not protection mode."""
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "transactional_password", codes=["SECURITY_FLOOR_APPLIED"])
    stepped = pix(bank, token).json()
    assert stepped["status"] == "challenge_required"
    assert stepped["why_category"] == "security_floor"
    assert stepped["challenge"]["why_category"] == "security_floor"
    bank.fake.plan("deny", codes=["SECURITY_FLOOR_APPLIED"])
    denied = pix(bank, token).json()
    assert denied["status"] == "denied" and denied["why_category"] == "security_floor"
    assert balance(bank, token) == "12500.00"


def test_pix_with_refused_signals_is_a_client_error(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.reject = (422, "INVALID_APP_SIGNALS")
    refused = pix(bank, token)
    assert refused.status_code == 422 and refused.json()["error"] == "INVALID_APP_SIGNALS"
    bank.fake.reject = (409, "IDEMPOTENCY_REQUEST_IN_PROGRESS")
    assert pix(bank, token).status_code == 409


def test_a_held_pix_reserves_the_amount_until_the_review_ends(bank: Bank) -> None:
    _, token = bound_session(bank, "lucia")  # 5000.00, a new account
    bank.fake.plan("manual_review", codes=["NEW_ACCOUNT_PIX_LIMIT"])
    held = pix(bank, token, "3500.00").json()
    assert held["status"] == "in_review"
    assert held["why_category"] == "new_account"
    assert held["operation"]["review_deadline"] is not None
    op = held["operation"]["operation_id"]
    assert balance(bank, token) == "1500.00"
    assert bank.get(f"/v1/pix/{op}", token=token).json()["status"] == "in_review"
    event = bank.fake.decision_bodies[-1]["event_id"]
    from uuid import UUID

    bank.fake.reviews[UUID(event)] = "released"
    released = bank.get(f"/v1/pix/{op}", token=token).json()
    assert released["status"] == "completed" and released["result"] == "released"
    assert balance(bank, token) == "1500.00"
    # Held again, then denied by the analyst: the money comes back.
    bank.fake.plan("manual_review", codes=["NEW_ACCOUNT_PIX_LIMIT"])
    second = pix(bank, token, "1000.00").json()["operation"]["operation_id"]
    assert balance(bank, token) == "500.00"
    bank.fake.reviews[UUID(bank.fake.decision_bodies[-1]["event_id"])] = "expired"
    expired = bank.get(f"/v1/pix/{second}", token=token).json()
    assert expired["status"] == "denied" and expired["result"] == "expired"
    assert balance(bank, token) == "1500.00"


def test_a_held_pix_keeps_its_state_while_the_orchestrator_is_down(bank: Bank) -> None:
    _, token = bound_session(bank, "lucia")
    bank.fake.plan("manual_review")
    op = pix(bank, token, "100.00").json()["operation"]["operation_id"]
    bank.fake.down = True
    assert bank.get(f"/v1/pix/{op}", token=token).json()["status"] == "in_review"
    bank.fake.down = False
    bank.fake.reviews.clear()
    assert bank.get(f"/v1/pix/{op}", token=token).json()["status"] == "in_review"


def test_a_held_pix_without_funds_is_denied(bank: Bank) -> None:
    _, token = bound_session(bank, "pedro")
    bank.fake.plan("step_up", "transactional_password")
    first = pix(bank, token, "700.00").json()
    attempt(bank, first["challenge"]["challenge_id"], "transactional_password", "2468", token)
    assert balance(bank, token) == "50.00"
    refused = pix(bank, token, "60.00")
    assert refused.status_code == 422 and refused.json()["error"] == "INSUFFICIENT_FUNDS"


def test_pix_checks_before_any_decision(bank: Bank) -> None:
    _, token = bound_session(bank)
    count = len(bank.fake.decision_bodies)
    bad_key = pix(bank, token, key="not-a-key")
    assert bad_key.status_code == 422 and bad_key.json()["error"] == "INVALID_PIX_KEY"
    assert pix(bank, token, "12500.01").json()["error"] == "INSUFFICIENT_FUNDS"
    assert pix(bank, token, "5000.01").json()["error"] == "PIX_LIMIT_EXCEEDED"
    assert pix(bank, token, 10.5).json()["error"] == "INVALID_REQUEST"  # a JSON number
    stale = pix(bank, token, app_signals=signals(bank.clock.now - timedelta(minutes=6)))
    assert stale.json()["error"] == "INVALID_APP_SIGNALS"
    assert len(bank.fake.decision_bodies) == count


def test_the_daily_limit_counts_todays_pix(bank: Bank) -> None:
    _, token = bound_session(bank, "ana")  # 48000.00
    for _ in range(4):
        assert pix(bank, token, "5000.00").json()["status"] == "completed"
    assert pix(bank, token, "0.01").json()["error"] == "PIX_LIMIT_EXCEEDED"


def test_key_lookup_shows_a_masked_synthetic_recipient(bank: Bank) -> None:
    _, token = bound_session(bank)
    found = bank.post("/v1/pix/keys/lookup", {"key": "+5511555000999"}, token=token).json()
    assert found["key_type"] == "phone" and "555000999" not in found["masked_key"]
    bad = bank.post("/v1/pix/keys/lookup", {"key": "nope"}, token=token)
    assert bad.status_code == 422
    assert bank.get("/v1/pix/00000000-0000-4000-8000-000000000000", token=token).status_code == 404


# --- Credit ------------------------------------------------------------------------------


def _credit(bank: Bank, token: str, amount: str = "5000.00", n: int = 12) -> dict:  # type: ignore[type-arg]
    body = {
        "amount_brl": amount,
        "installments": n,
        "app_signals": signals(bank.clock.now, typing=None),
    }
    return bank.post("/v1/credit/requests", body, token=token).json()  # type: ignore[no-any-return]


def test_credit_offer_simulation_and_allowed_request(bank: Bank) -> None:
    _, token = bound_session(bank)
    offer = bank.get("/v1/credit/offer", token=token).json()
    assert offer["limit_brl"] == "30000.00" and offer["installment_choices"] == [6, 12, 18, 24]
    assert offer["monthly_rate_pct"] == "2.49"
    sim = bank.post(
        "/v1/credit/simulations", {"amount_brl": "5000.00", "installments": 12}, token=token
    ).json()
    assert sim["installment_brl"] == "487.14" and sim["iof_brl"] == "0.00"
    out = bank.post(
        "/v1/credit/simulations", {"amount_brl": "50000.00", "installments": 12}, token=token
    )
    assert out.status_code == 422 and out.json()["error"] == "CREDIT_OUT_OF_RANGE"
    done = _credit(bank, token)
    assert done["status"] == "completed"
    assert done["operation"]["details"]["installments"] == 12
    assert bank.fake.decision_bodies[-1]["use_case"] == "credit_request"
    assert balance(bank, token) == "17500.00"


def test_credit_review_disburses_only_when_released(bank: Bank) -> None:
    from uuid import UUID

    _, token = bound_session(bank)
    bank.fake.plan("manual_review", codes=["KYC_PENDING"])
    review = _credit(bank, token)
    assert review["status"] == "in_review" and review["why_category"] == "protection_mode"
    op = review["operation"]["operation_id"]
    assert balance(bank, token) == "12500.00"
    bank.fake.reviews[UUID(bank.fake.decision_bodies[-1]["event_id"])] = "released"
    assert bank.get(f"/v1/credit/requests/{op}", token=token).json()["status"] == "completed"
    assert balance(bank, token) == "17500.00"
    bank.fake.plan("manual_review")
    other = _credit(bank, token)["operation"]["operation_id"]
    bank.fake.reviews[UUID(bank.fake.decision_bodies[-1]["event_id"])] = "denied"
    assert bank.get(f"/v1/credit/requests/{other}", token=token).json()["result"] == "denied"
    assert balance(bank, token) == "17500.00"


def test_credit_step_up_failure_goes_to_review(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "otp_whatsapp", ["DEVICE_NEW"])
    answer = _credit(bank, token)
    assert answer["why_category"] == "new_device"
    cid = answer["challenge"]["challenge_id"]
    for _ in range(3):
        last = attempt(bank, cid, "otp_whatsapp", "999999", token).json()
    assert last["status"] == "in_review"
    assert last["operation"]["status"] == "in_review"
    assert balance(bank, token) == "12500.00"


def test_credit_step_up_pass_disburses(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "otp_whatsapp")
    cid = _credit(bank, token, "1000.00")["challenge"]["challenge_id"]
    assert attempt(bank, cid, "otp_whatsapp", "123456", token).json()["status"] == "completed"
    assert balance(bank, token) == "13500.00"


def test_credit_denied_or_unreachable_contracts_nothing(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("deny")
    assert _credit(bank, token)["status"] == "denied"
    bank.fake.down = True
    assert _credit(bank, token)["status"] == "denied"
    assert balance(bank, token) == "12500.00"
