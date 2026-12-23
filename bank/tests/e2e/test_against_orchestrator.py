"""End to end against a running orchestrator (memory mode is enough), over real HTTP.

Run with ``BANK_E2E_ORCHESTRATOR_URL=http://localhost:8000`` and the orchestrator started
with ``AAO_DEMO_SCENARIOS=true`` (the demo compose does both). Skipped otherwise. The
orchestrator's real simulators answer: the bank's devices get their pinned demo profile and
scenarios steer them (step 5.3). Assertions stay on what every policy guarantees: the
seeded active policy is ``policy-v1`` until the PM promotes another, and only ``policy-v4``
and later ask face on a profile change or hold a new account's large Pix.
"""

import os
from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from bank_sim.adapters.orchestrator_http import HttpOrchestrator
from bank_sim.config import DEMO_AAO_API_KEY
from bank_sim.main import create_app, memory_store
from bank_sim.ports.orchestrator import Decision, DecisionRequest
from tests.conftest import Bank, Clock, settings_for_tests
from tests.fake_orchestrator import FakeOrchestrator
from tests.helpers import Install, attempt, balance, bind, login, pix, signals

URL = os.environ.get("BANK_E2E_ORCHESTRATOR_URL")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(URL is None, reason="BANK_E2E_ORCHESTRATOR_URL not set"),
]

#: Answers the orchestrator's simulators accept (documented SYNTHETIC demo values).
PASS = {
    "otp_sms": "123456",
    "otp_whatsapp": "123456",
    "transactional_password": "2468",
    "face_biometrics": "capture-demo-ok",
    "face_bureau_match": "capture-demo-bureau-ok",
}


class Recording(HttpOrchestrator):
    """The real client, keeping the decisions so tests can read the reason codes."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        super().__init__(client, DEMO_AAO_API_KEY)
        self.decisions: list[Decision] = []

    async def decide(self, request: DecisionRequest, idempotency_key: str) -> Decision:
        decision = await super().decide(request, idempotency_key)
        self.decisions.append(decision)
        return decision


@pytest.fixture
def recording() -> Recording:
    assert URL is not None
    return Recording(httpx.AsyncClient(base_url=URL, timeout=5.0))


@pytest.fixture
def real(recording: Recording) -> Iterator[Bank]:
    import asyncio

    assert URL is not None
    settings = settings_for_tests()
    store = asyncio.run(memory_store(settings))
    app = create_app(settings, store=store, orchestrator=recording)
    with TestClient(app) as test_client:
        yield Bank(test_client, FakeOrchestrator(), Clock(), store)


def _through(bank: Bank, answer: dict, token: str | None) -> dict:  # type: ignore[type-arg]
    """Pass the challenge if there is one; ``token``: the session, else the flow token."""
    if answer["status"] != "challenge_required":
        return answer
    challenge = answer["challenge"]
    bearer = token or answer["flow_token"]
    if challenge["factor"].startswith("otp"):
        bank.post(f"/v1/challenges/{challenge['challenge_id']}/dispatch", token=bearer)
    done = attempt(
        bank, challenge["challenge_id"], challenge["factor"], PASS[challenge["factor"]], bearer
    )
    assert done.status_code == 200, done.text
    return done.json()  # type: ignore[no-any-return]


def test_bind_login_and_pix_against_the_real_orchestrator(real: Bank) -> None:
    install = Install()
    bound = _through(real, bind(real, install).json(), None)
    assert bound["status"] == "completed", bound
    logged = _through(real, login(real, install).json(), None)
    assert logged["status"] == "completed", logged
    token = logged["session"]["token"]
    sent = _through(real, pix(real, token, "50.00").json(), token)
    assert sent["status"] == "completed", sent
    assert balance(real, token) == "12450.00"
    # A retry with the same key replays the orchestrator's decision too.
    key = str(uuid4())
    first = pix(real, token, "10.00", idem=key)
    again = pix(real, token, "10.00", idem=key)
    assert again.headers["Idempotent-Replayed"] == "true"
    assert again.json()["status"] == first.json()["status"]


def test_travel_scenario_steers_the_device_simulator(real: Bank) -> None:
    install = Install()
    assert _through(real, bind(real, install, "joao").json(), None)["status"] == "completed"
    travel = signals(
        real.clock.now,
        source="scenario",
        scenario="travel",
        geo={"geohash": "7nxz0", "permission": "granted"},
    )
    answer = login(real, install, "joao", app_signals=travel).json()
    # LOCATION_MISMATCH adds risk: never a plain allow without it being explained.
    if answer["status"] != "completed":
        assert answer["why_category"] in {"new_place", "protection_mode", "new_device"}
    events = real.get("/v1/demo/events", token=_through(real, answer, None)["session"]["token"])
    assert events.json()[0]["scenario"] == "travel"


def test_onboarding_through_the_bureau_selfie(real: Bank) -> None:
    install = Install()
    body = {
        "identity_id": "synth-05",
        "install_id": str(install.install_id),
        "device_secret": install.secret,
        "app_signals": signals(real.clock.now, typing=None),
    }
    answer = real.post("/v1/onboarding/accounts", body).json()
    assert answer["status"] in {"completed", "challenge_required"}, answer
    if answer["status"] == "challenge_required" and answer["challenge"]["factor"].startswith(
        "face"
    ):
        # policy-v4+: no face is enrolled yet, so the selfie goes to the face bureau.
        assert answer["challenge"]["factor"] == "face_bureau_match"
    done = _through(real, answer, None)
    assert done["status"] == "completed", done
    assert real.get("/v1/me", token=done["session"]["token"]).json()["balance_brl"] == "1000.00"


def test_a_new_account_pix_over_the_limit_is_held_or_booked_never_lost(real: Bank) -> None:
    install = Install()
    assert _through(real, bind(real, install, "lucia").json(), None)["status"] == "completed"
    token = _through(real, login(real, install, "lucia").json(), None)["session"]["token"]
    held = _through(real, pix(real, token, "3500.00").json(), token)
    # Either way 3,500.00 left the available balance: sent, or reserved while held.
    assert balance(real, token) == "1500.00", held
    if held["status"] == "in_review":  # policy-v4+: the new-account Pix limit (ADR-0028)
        assert held["why_category"] == "new_account"
        assert held["operation"]["review_deadline"] is not None
        op = held["operation"]["operation_id"]
        assert real.get(f"/v1/pix/{op}", token=token).json()["status"] == "in_review"
    else:
        assert held["status"] == "completed", held


def test_sim_swap_scenario_reaches_the_sim_check(real: Bank, recording: Recording) -> None:
    install = Install()
    assert _through(real, bind(real, install, "ana").json(), None)["status"] == "completed"
    token = _through(real, login(real, install, "ana").json(), None)["session"]["token"]
    swap = signals(real.clock.now, source="scenario", scenario="sim_swap")
    answer = pix(real, token, "4000.00", app_signals=swap).json()
    decision = recording.decisions[-1]
    if "SIM_CHANGED_RECENTLY" in decision.reason_codes:  # a policy with [sim_check]: v4+
        assert answer["why_category"] == "recent_change"
        assert not (decision.selected_factor or "").startswith("otp")
    else:  # policy-v1..v3 never ask the carrier
        assert decision.policy_version in {"policy-v1", "policy-v2", "policy-v3"}
