"""Onboarding, login, binding and sessions through the API, over the fake orchestrator."""

import json
from datetime import timedelta
from typing import Any
from uuid import uuid4

from bank_sim.domain.ids import device_id_for, event_id_for, sha256_hex
from tests.conftest import Bank
from tests.helpers import Install, attempt, bind, bound_session, login, signals


def _open(bank: Bank, install: Install, identity: str = "synth-01", **extra: object) -> Any:
    body = {
        "identity_id": identity,
        "install_id": str(install.install_id),
        "device_secret": install.secret,
        "app_signals": signals(bank.clock.now, typing=None),
        **extra,
    }
    return bank.post("/v1/onboarding/accounts", body)


# --- Onboarding --------------------------------------------------------------------------


def test_identities_are_synthetic_and_masked(bank: Bank) -> None:
    identities = bank.get("/v1/onboarding/identities").json()
    assert len(identities) == 20
    first = identities[0]
    assert first["masked_cpf"].startswith("***.")
    assert "•" in first["masked_phone"]
    assert first["has_account"] is False


def test_open_account_with_face_then_set_password_and_log_in(bank: Bank) -> None:
    install = Install()
    bank.fake.plan("step_up", "face_bureau_match", ["SECURITY_FLOOR_APPLIED"])
    answer = _open(bank, install).json()
    assert answer["status"] == "challenge_required"
    assert answer["challenge"]["factor"] == "face_bureau_match"
    # The floor alone is its own category (ADR-0052 5.7b, Q9); the app shows the
    # protection_mode sentence for it outside a Pix.
    assert answer["why_category"] == "security_floor"
    flow = answer["flow_token"]
    challenge = answer["challenge"]["challenge_id"]
    # The decision went out as a profile change of the identity's future customer number.
    sent = bank.fake.decision_bodies[-1]
    assert sent["use_case"] == "profile_change"
    assert sent["subject_id"] == "bank-cust-101"
    assert sent["customer_document"] == "14435431955"
    assert str(install.install_id) not in json.dumps(sent)
    done = attempt(bank, challenge, "face_bureau_match", "capture-demo-bureau-ok", flow).json()
    assert done["status"] == "completed"
    token = done["session"]["token"]
    assert done["session"]["password_set"] is False
    me = bank.get("/v1/me", token=token).json()
    assert me["balance_brl"] == "1000.00"
    assert me["handle"] == "bruno.andrade"
    # First password, then a normal login on the bound install.
    assert (
        bank.client.put(
            "/v1/me/password",
            json={"password": "1234"},
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())},
        ).json()["error"]
        == "WEAK_PASSWORD"
    )
    ok = bank.client.put(
        "/v1/me/password",
        json={"password": "2580"},
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())},
    )
    assert ok.json() == {"password_set": True}
    again = bank.client.put(
        "/v1/me/password",
        json={"password": "2581"},
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())},
    )
    assert again.json()["error"] == "PASSWORD_ALREADY_SET"
    assert login(bank, install, "bruno.andrade", "2580").json()["status"] == "completed"
    assert bank.get("/v1/onboarding/identities").json()[0]["has_account"] is True
    cards = bank.get("/v1/customers").json()
    assert {
        "handle": "bruno.andrade",
        "first_name": "Bruno",
        "masked_cpf": "***.354.319-**",
    } in cards


def test_open_account_allowed_at_once(bank: Bank) -> None:
    answer = _open(bank, Install()).json()
    assert answer["status"] == "completed"
    assert answer["session"]["token"]


def test_a_second_account_for_the_same_identity_is_refused(bank: Bank) -> None:
    assert _open(bank, Install()).json()["status"] == "completed"
    again = _open(bank, Install())
    assert again.status_code == 409
    assert again.json()["error"] == "IDENTITY_HAS_ACCOUNT"


def test_onboarding_refuses_unknown_identities_and_any_typed_cpf(bank: Bank) -> None:
    assert _open(bank, Install(), "synth-99").json()["error"] == "IDENTITY_NOT_FOUND"
    typed = _open(bank, Install(), cpf="12345678909")
    assert typed.status_code == 422
    assert "12345678909" not in typed.text
    assert typed.json()["fields"] == ["<unknown>"]


def test_onboarding_selfie_failure_opens_nothing(bank: Bank) -> None:
    install = Install()
    bank.fake.plan("step_up", "face_bureau_match")
    answer = _open(bank, install).json()
    flow, challenge = answer["flow_token"], answer["challenge"]["challenge_id"]
    for _ in range(2):
        assert (
            attempt(bank, challenge, "face_bureau_match", "capture-x", flow).json()["status"]
            == "challenge_required"
        )
    last = attempt(bank, challenge, "face_bureau_match", "capture-x", flow).json()
    assert last["status"] == "in_review"
    assert last["session"] is None
    assert bank.get("/v1/onboarding/identities").json()[0]["has_account"] is False


def test_onboarding_deny_and_unavailable(bank: Bank) -> None:
    bank.fake.plan("deny", codes=["DEVICE_EMULATOR"])
    denied = _open(bank, Install()).json()
    assert denied == {
        "status": "denied",
        "why_category": "protection_mode",
        "challenge": None,
        "flow_token": None,
        "session": None,
        "operation": None,
    }
    bank.fake.down = True
    down = _open(bank, Install())
    assert down.status_code == 503
    assert down.json()["error"] == "ORCHESTRATOR_UNAVAILABLE"


# --- Login on a bound install ------------------------------------------------------------


def test_login_allow_sends_a_pseudonymous_device_and_the_signals_unchanged(bank: Bank) -> None:
    install, _ = bound_session(bank)
    key = str(uuid4())
    body = {
        "handle": "marina",
        "password": "2468",
        "install_id": str(install.install_id),
        "device_secret_sha256": install.digest,
        "app_signals": signals(bank.clock.now),
    }
    answer = bank.post("/v1/sessions", body, key=key)
    assert answer.status_code == 200
    assert answer.headers["Idempotent-Replayed"] == "false"
    token = answer.json()["session"]["token"]
    assert answer.json()["session"]["idle_timeout_seconds"] == 600
    sent = bank.fake.decision_bodies[-1]
    request = bank.fake.requests[-1]
    assert request.headers["Idempotency-Key"] == key
    assert sent["event_id"] == str(event_id_for(key))
    assert sent["use_case"] == "login" and sent["subject_id"] == "bank-cust-1"
    assert sent["device_id"] == device_id_for(
        install.install_id, b"bank-device-key-synthetic-not-secret-0000"
    )
    assert sent["app_signals"] == json.loads(json.dumps(body["app_signals"]))
    assert sent["cost_center"] == "CC-5500" and sent["business_unit"] == "digital-bank"
    assert "consumer_id" not in sent
    # A retry replays: the same token, no new decision.
    count = len(bank.fake.decision_bodies)
    again = bank.post("/v1/sessions", body, key=key)
    assert again.headers["Idempotent-Replayed"] == "true"
    assert again.json()["session"]["token"] == token
    assert len(bank.fake.decision_bodies) == count


def test_the_session_token_is_stored_hashed(bank: Bank) -> None:
    _, token = bound_session(bank)
    import asyncio

    assert asyncio.run(bank.store.session(sha256_hex(token))) is not None
    assert asyncio.run(bank.store.session(token)) is None


def test_login_step_up_then_pass(bank: Bank) -> None:
    install, _ = bound_session(bank)
    bank.fake.plan("step_up", "otp_sms", ["LOCATION_MISMATCH"])
    answer = login(bank, install).json()
    assert answer["status"] == "challenge_required"
    assert answer["why_category"] == "new_place"
    assert answer["challenge"]["demo_otp_code"] == "123456"
    flow, cid = answer["flow_token"], answer["challenge"]["challenge_id"]
    sent = bank.post(f"/v1/challenges/{cid}/dispatch", token=flow).json()
    assert sent["challenge"]["dispatched"] is True
    done = attempt(bank, cid, "otp_sms", "123456", flow).json()
    assert done["status"] == "completed"
    assert done["session"]["token"]
    logins = bank.get("/v1/security/logins", token=done["session"]["token"]).json()
    assert logins[0]["result"] == "confirmed" and logins[0]["factor_family"] == "code"


def test_login_deny_and_failed_challenge_are_blocked_attempts(bank: Bank) -> None:
    install, token = bound_session(bank)
    bank.fake.plan("deny", codes=["FRAUD_FLAGS"])
    assert login(bank, install).json()["status"] == "denied"
    bank.fake.plan("step_up", "otp_sms")
    answer = login(bank, install).json()
    flow, cid = answer["flow_token"], answer["challenge"]["challenge_id"]
    for _ in range(3):
        last = attempt(bank, cid, "otp_sms", "000000", flow).json()
    assert last["status"] == "denied"
    closed = attempt(bank, cid, "otp_sms", "123456", flow)
    assert closed.status_code == 409 and closed.json()["error"] == "CHALLENGE_CLOSED"
    results = [r["result"] for r in bank.get("/v1/security/logins", token=token).json()]
    assert results.count("blocked") == 2


def test_login_unavailable_is_503_and_never_a_session(bank: Bank) -> None:
    install, _ = bound_session(bank)
    bank.fake.down = True
    answer = login(bank, install)
    assert answer.status_code == 503
    assert answer.json() == {
        "error": "ORCHESTRATOR_UNAVAILABLE",
        "message": "the bank could not get a security decision; try again",
    }
    bank.fake.down = False
    bank.fake.status_override = 500
    assert login(bank, install).status_code == 503
    bank.fake.status_override = None
    # The same key works once the orchestrator is back (nothing was recorded).
    assert login(bank, install).status_code == 200


def test_wrong_password_counts_and_locks(bank: Bank) -> None:
    install, _ = bound_session(bank)
    first = login(bank, install, password="0000")
    assert first.status_code == 401
    assert first.json()["remaining_attempts"] == 2
    assert login(bank, install, password="0000").json()["remaining_attempts"] == 1
    locked = login(bank, install, password="0000")
    assert locked.status_code == 423
    assert login(bank, install).status_code == 423
    bank.clock.now += timedelta(minutes=16)
    assert login(bank, install).status_code == 200
    assert login(bank, install, handle="nobody").json()["error"] == "INVALID_CREDENTIALS"


def test_login_needs_a_bound_install_and_its_credential(bank: Bank) -> None:
    unbound = login(bank, Install())
    assert unbound.status_code == 409 and unbound.json()["error"] == "INSTALL_NOT_BOUND"
    install, _ = bound_session(bank)
    install.digest = "0" * 64
    wrong = login(bank, install)
    assert wrong.status_code == 401 and wrong.json()["error"] == "INVALID_DEVICE_CREDENTIAL"


def test_the_session_ends_after_10_minutes_idle(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.clock.now += timedelta(minutes=9)
    assert bank.get("/v1/me", token=token).status_code == 200
    bank.clock.now += timedelta(minutes=9)
    assert bank.get("/v1/me", token=token).status_code == 200
    bank.clock.now += timedelta(minutes=11)
    expired = bank.get("/v1/me", token=token)
    assert expired.status_code == 401 and expired.json()["error"] == "SESSION_EXPIRED"
    assert bank.get("/v1/me", token=token).json()["error"] == "UNAUTHENTICATED"
    assert bank.get("/v1/me").json()["error"] == "UNAUTHENTICATED"
    assert bank.client.get("/v1/me", headers={"Authorization": "Basic x"}).status_code == 401


def test_logout_revokes_the_session(bank: Bank) -> None:
    _, token = bound_session(bank)
    assert bank.post("/v1/sessions/logout", token=token).status_code == 204
    assert bank.get("/v1/me", token=token).status_code == 401


# --- Binding a new install ---------------------------------------------------------------


def test_a_third_install_must_replace_one_and_the_replaced_loses_its_session(bank: Bank) -> None:
    first, first_token = bound_session(bank)
    bound_session(bank)
    third = Install()
    full = bind(bank, third)
    assert full.status_code == 409
    devices = full.json()["bound_devices"]
    assert len(devices) == 2
    replace = devices[0]["binding_id"]
    bank.fake.plan("step_up", "face_biometrics", ["SECURITY_FLOOR_APPLIED"])
    answer = bind(bank, third, replace_binding_id=replace).json()
    assert answer["why_category"] == "new_device"
    flow, cid = answer["flow_token"], answer["challenge"]["challenge_id"]
    done = attempt(bank, cid, "face_biometrics", "capture-demo-ok", flow).json()
    assert done["status"] == "completed"
    token = done["session"]["token"]
    assert bank.get("/v1/me", token=first_token).status_code == 401
    view = bank.get("/v1/security/devices", token=token).json()
    assert len(view["trusted"]) == 2 and len(view["previous"]) == 1
    assert view["max_trusted"] == 2
    assert sum(d["this_device"] for d in view["trusted"]) == 1
    assert login(bank, first).json()["error"] == "INSTALL_NOT_BOUND"


def test_binding_checks(bank: Bank) -> None:
    install, _ = bound_session(bank)
    assert bind(bank, install).json()["error"] == "INSTALL_ALREADY_BOUND"
    unknown = bind(bank, Install(), replace_binding_id=str(uuid4()))
    assert unknown.status_code == 404
    bank.fake.plan("manual_review")
    assert bind(bank, Install()).json()["status"] == "in_review"
    bank.fake.plan("deny")
    assert bind(bank, Install()).json()["status"] == "denied"
    bank.fake.down = True
    assert bind(bank, Install()).status_code == 503


def test_a_bind_challenge_failure_binds_nothing(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, Install(), handle="joao").json()
    flow, cid = answer["flow_token"], answer["challenge"]["challenge_id"]
    for _ in range(3):
        last = attempt(bank, cid, "face_biometrics", "capture-demo-spoof", flow).json()
    assert last["status"] == "denied"
    _install, token = bound_session(bank, "joao")
    assert len(bank.get("/v1/security/devices", token=token).json()["trusted"]) == 1
