"""Security center and demo reads; the demo exists only with BANK_DEMO=true."""

from collections.abc import Iterator

import pytest

from tests.conftest import Bank, make_bank
from tests.fake_orchestrator import FakeOrchestrator
from tests.helpers import Install, bound_session, login, pix, signals


def test_security_center_reads(bank: Bank) -> None:
    install, token = bound_session(bank)
    bank.clock.now = bank.clock.now.replace(microsecond=0)
    assert login(bank, install).json()["status"] == "completed"
    logins = bank.get("/v1/security/logins", token=token).json()
    assert logins[0]["region"] == "São Paulo"
    assert logins[0]["result"] == "ok" and logins[0]["factor_family"] is None
    limits = bank.get("/v1/security/pix-limits", token=token).json()
    assert limits["day"] == {"per_pix_brl": "5000.00", "per_day_brl": "20000.00"}
    me = bank.get("/v1/me", token=token).json()
    assert me["masked_cpf"].startswith("***.") and me["password_set"] is True
    assert "cpf" not in me


def test_a_login_without_location_has_no_region(bank: Bank) -> None:
    install, token = bound_session(bank)
    login(bank, install, app_signals=signals(bank.clock.now, geo={"permission": "denied"}))
    assert bank.get("/v1/security/logins", token=token).json()[0]["region"] is None
    login(bank, install, app_signals=None)
    assert bank.get("/v1/security/logins", token=token).json()[0]["region"] is None


def test_demo_status_events_and_scenarios(bank: Bank) -> None:
    status = bank.get("/v1/demo").json()
    assert status["otp_code"] == "123456"
    assert {c["handle"] for c in status["customers"]} == {"marina", "joao", "ana", "pedro", "lucia"}
    assert "travel" in status["scenarios"]
    _, token = bound_session(bank)
    scenario = signals(bank.clock.now, source="scenario", scenario="travel")
    bank.fake.plan("step_up", "transactional_password", ["LOCATION_MISMATCH"])
    pix(bank, token, "100.00", app_signals=scenario)
    sent = bank.fake.decision_bodies[-1]["app_signals"]
    assert sent["source"] == "scenario" and sent["scenario"] == "travel"
    events = bank.get("/v1/demo/events", token=token).json()
    assert events[0]["scenario"] == "travel" and events[0]["why_category"] == "new_place"
    assert events[0]["use_case"] == "pix" and events[0]["amount_brl"] == "100.00"


@pytest.fixture
def plain_bank(fake: FakeOrchestrator) -> Iterator[Bank]:
    yield from make_bank(fake, demo=False)


def test_without_demo_mode_scenarios_are_refused_and_demo_is_hidden(plain_bank: Bank) -> None:
    bank = plain_bank
    assert bank.get("/v1/demo").status_code == 404
    _, token = bound_session(bank)
    scenario = signals(bank.clock.now, source="scenario", scenario="sim_swap")
    refused = pix(bank, token, app_signals=scenario)
    assert refused.status_code == 422 and refused.json()["error"] == "INVALID_APP_SIGNALS"
    bank.fake.plan("step_up", "otp_sms")
    install = Install()
    from tests.helpers import bind

    answer = bind(bank, install).json()
    assert answer["challenge"]["demo_otp_code"] is None
    assert bank.get("/v1/demo/events", token=token).status_code == 404


def test_health(bank: Bank) -> None:
    assert bank.get("/health").json() == {"status": "ok", "demo": "on"}


def test_a_422_never_echoes_a_signal_value(bank: Bank) -> None:
    _, token = bound_session(bank)
    raw = signals(bank.clock.now)
    raw["network"]["MyHomeWiFi-synthetic"] = "secret-value"
    raw["geo"]["lat"] = -23.55123
    answer = pix(bank, token, app_signals=raw)
    assert answer.status_code == 422
    assert answer.json()["error"] == "INVALID_APP_SIGNALS"
    for leaked in ("MyHomeWiFi-synthetic", "secret-value", "-23.55123"):
        assert leaked not in answer.text
    missing = bank.client.post(
        "/v1/pix", json={"key": "x"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert missing.status_code == 422
    assert "header.Idempotency-Key" in missing.json()["fields"]


def test_demo_status_says_whether_the_orchestrator_applies_directives(
    fake: FakeOrchestrator,
) -> None:
    for declared in (True, False):
        for bank in make_bank(fake, demo=True, demo_directives=declared):
            assert bank.get("/v1/demo").json()["directives"] is declared


def test_masked_phone_shows_only_the_area_code_and_the_last_digits() -> None:
    from bank_sim.domain.phone import mask_phone

    assert mask_phone("+5511555000001") == "(11) •••••-0001"
    assert mask_phone("+551133334444") == "(11) ••••-4444"
    assert mask_phone("+1555000001") is None
    assert mask_phone("+55115") is None
    assert mask_phone("+55abc") is None
