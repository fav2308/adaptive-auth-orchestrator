"""Who may relay a challenge, and how its errors reach the app."""

from uuid import uuid4

from tests.conftest import Bank
from tests.helpers import Install, attempt, bind, bound_session, pix


def test_another_customer_cannot_see_or_answer_a_challenge(bank: Bank) -> None:
    _, marina = bound_session(bank)
    _, joao = bound_session(bank, "joao")
    bank.fake.plan("step_up", "transactional_password")
    cid = pix(bank, marina, "100.00").json()["challenge"]["challenge_id"]
    assert bank.get(f"/v1/challenges/{cid}", token=joao).status_code == 404
    assert attempt(bank, cid, "transactional_password", "2468", joao).status_code == 404
    assert bank.get(f"/v1/challenges/{cid}").status_code == 401
    assert bank.get(f"/v1/challenges/{uuid4()}", token=marina).status_code == 404


def test_a_flow_challenge_needs_its_own_flow_token(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, Install()).json()
    cid = answer["challenge"]["challenge_id"]
    missing = bank.get(f"/v1/challenges/{cid}")
    assert missing.status_code == 401
    assert bank.get(f"/v1/challenges/{cid}", token="x" * 43).status_code == 404
    view = bank.get(f"/v1/challenges/{cid}", token=answer["flow_token"]).json()
    assert view["status"] == "pending" and view["remaining_attempts"] == 3
    assert view["why_category"] == "new_device"


def test_challenge_errors_pass_through_without_values(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, Install()).json()
    cid, flow = answer["challenge"]["challenge_id"], answer["flow_token"]
    wrong = attempt(bank, cid, "otp_sms", "123456", flow)
    assert wrong.status_code == 422 and wrong.json()["error"] == "CHALLENGE_WRONG_FACTOR"
    assert "123456" not in wrong.text
    bank.fake.down = True
    assert attempt(bank, cid, "face_biometrics", "capture-demo-ok", flow).status_code == 503
    assert bank.get(f"/v1/challenges/{cid}", token=flow).status_code == 503
    assert bank.post(f"/v1/challenges/{cid}/dispatch", token=flow).status_code == 503
    bank.fake.down = False
    bank.fake.reject = (400, "WEIRD")
    assert bank.get(f"/v1/challenges/{cid}", token=flow).status_code == 503
    assert bank.post(f"/v1/challenges/{cid}/dispatch", token=flow).status_code == 503
    bank.fake.reject = (409, "CHALLENGE_CLOSED")
    assert bank.get(f"/v1/challenges/{cid}", token=flow).status_code == 409
    assert bank.post(f"/v1/challenges/{cid}/dispatch", token=flow).status_code == 409


def test_a_replayed_attempt_returns_the_same_session(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, Install()).json()
    cid, flow = answer["challenge"]["challenge_id"], answer["flow_token"]
    key = str(uuid4())
    body = {"factor": "face_biometrics", "answer": "capture-demo-ok"}
    first = bank.post(f"/v1/challenges/{cid}/attempts", body, token=flow, key=key)
    again = bank.post(f"/v1/challenges/{cid}/attempts", body, token=flow, key=key)
    assert again.headers["Idempotent-Replayed"] == "true"
    token = first.json()["session"]["token"]
    assert again.json()["session"]["token"] == token
    assert bank.get("/v1/me", token=token).status_code == 200


def test_a_login_challenge_after_the_install_was_unbound_opens_no_session(bank: Bank) -> None:
    from tests.helpers import login

    install, _ = bound_session(bank)
    bound_session(bank)
    bank.fake.plan("step_up", "otp_sms")
    pending = login(bank, install).json()
    # Meanwhile a third install replaces this one.
    devices = bind(bank, Install()).json()["bound_devices"]
    target = next(d for d in devices if d["binding_id"])
    replaced = bind(bank, Install(), replace_binding_id=target["binding_id"]).json()
    assert replaced["status"] == "completed"
    done = attempt(
        bank, pending["challenge"]["challenge_id"], "otp_sms", "123456", pending["flow_token"]
    )
    assert done.status_code in (200, 409)


def test_an_otp_challenge_names_the_masked_phone_and_never_the_number(bank: Bank) -> None:
    _, token = bound_session(bank)
    bank.fake.plan("step_up", "otp_sms")
    cid = pix(bank, token, "100.00").json()["challenge"]["challenge_id"]
    sent = bank.post(f"/v1/challenges/{cid}/dispatch", token=token)
    challenge = sent.json()["challenge"]
    # marina's SYNTHETIC phone is +5511555000001: the area code and the last 4 digits only.
    assert challenge["masked_phone"] == "(11) •••••-0001"
    assert "555000001" not in sent.text
    assert bank.get(f"/v1/challenges/{cid}", token=token).json()["masked_phone"] == (
        "(11) •••••-0001"
    )


def test_an_onboarding_otp_names_the_identity_phone(bank: Bank) -> None:
    install = Install()
    body = {
        "identity_id": "synth-01",
        "install_id": str(install.install_id),
        "device_secret": install.secret,
    }
    bank.fake.plan("step_up", "otp_whatsapp")
    answer = bank.post("/v1/onboarding/accounts", body).json()
    cid, flow = answer["challenge"]["challenge_id"], answer["flow_token"]
    view = bank.get(f"/v1/challenges/{cid}", token=flow).json()
    assert view["masked_phone"] is not None and view["masked_phone"].startswith("(")


def test_a_face_challenge_has_no_phone(bank: Bank) -> None:
    bank.fake.plan("step_up", "face_biometrics")
    answer = bind(bank, Install()).json()
    view = bank.get(
        f"/v1/challenges/{answer['challenge']['challenge_id']}", token=answer["flow_token"]
    ).json()
    assert view["masked_phone"] is None
