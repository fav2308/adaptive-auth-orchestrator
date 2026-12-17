"""Shadow rollout of policy-v4 end to end (ADR-0029 runbook, step 4).

Real Postgres and Redis, the operator CLI and the HTTP API, as in
``docs/runbooks/shadow-policy-v4.md``: seed; activate policy-v3; put policy-v4 in shadow;
two weeks of traffic including a mule account, a SIM swap and a customer without an enrolled
face; export the lake; read the shadow report; promote.
"""

import asyncio
import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from orchestrator.adapters.demo_profiles import DEMO_API_KEYS
from orchestrator.bootstrap import Runtime, app_runtime
from orchestrator.cli import main
from orchestrator.config import Settings
from orchestrator.main import create_app
from tests.factories import FIXED_NOW

pytestmark = pytest.mark.integration

CONSUMERS = {
    "login": {"consumer_id": "cards-app", "cost_center": "CC-4120", "business_unit": "cards"},
    "pix": {"consumer_id": "pix-app", "cost_center": "CC-3300", "business_unit": "payments"},
    "profile_change": {
        "consumer_id": "registry-app",
        "cost_center": "CC-2210",
        "business_unit": "registry",
    },
}


async def _cli(url: str, *args: str) -> None:
    code = await asyncio.to_thread(main, ["--database-url", url, *args])
    assert code == 0, args


class _Traffic:
    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(runtime)), base_url="http://test"
        )

    async def decide(
        self,
        day: float,
        use_case: str,
        subject: str = "subj-demo-regular",
        device: str = "dev-demo-trusted",
        value: str | None = None,
    ) -> dict[str, Any]:
        at = FIXED_NOW + timedelta(days=day)
        self.runtime.decisions.clock = lambda: at
        event_id = str(uuid4())
        body: dict[str, Any] = {
            **CONSUMERS[use_case],
            "event_id": event_id,
            "timestamp": at.isoformat(),
            "use_case": use_case,
            "channel": "app",
            "subject_id": subject,
            "device_id": device,
        }
        if value is not None:
            body["value_brl"] = value
        consumer = CONSUMERS[use_case]["consumer_id"]
        response = await self.client.post(
            "/v1/decisions",
            json=body,
            headers={
                "Idempotency-Key": f"k-{event_id}",
                "Authorization": f"Bearer {DEMO_API_KEYS[consumer]}",
            },
        )
        assert response.status_code == 200, response.text
        data: dict[str, Any] = response.json()
        return data


async def test_policy_v4_shadow_rollout(
    engine: AsyncEngine, redis_client: Redis, database_url: str, tmp_path: Path
) -> None:
    # 1. Seed, activate v3, put v4 in shadow (B-i).
    for group in ("prices", "consumers", "policies"):
        await _cli(database_url, group, "seed", "--approved-by", "ops-01")
    await _cli(database_url, "apikeys", "seed-demo", "--approved-by", "ops-01")
    await _cli(database_url, "policies", "activate", "policy-v3", "--approved-by", "po-01")
    await _cli(database_url, "policies", "shadow", "policy-v4", "--approved-by", "po-01")

    settings = Settings(
        storage_backend="postgres",
        database_url=database_url,
        idempotency_backend="redis",
        redis_url=os.environ["AAO_TEST_REDIS_URL"],
        sim_device_latency_ms=0,
        sim_bureau_latency_ms=0,
        sim_simswap_latency_ms=0,
    )
    async with app_runtime(settings) as runtime:
        traffic = _Traffic(runtime)
        # 2. Two weeks of demo traffic: the response always comes from policy-v3.
        for day in range(15):
            login = await traffic.decide(day, "login")
            assert (login["policy_version"], login["outcome"]) == ("policy-v3", "allow")
            change = await traffic.decide(day + 0.1, "profile_change")
            assert change["selected_factor"] == "otp_whatsapp"
        mule = "subj-demo-new-account"
        assert (await traffic.decide(3, "pix", mule, value="2000.00"))["outcome"] == "step_up"
        held = await traffic.decide(3.1, "pix", mule, value="1500.00")
        assert held["outcome"] != "manual_review"  # held in shadow only
        await traffic.decide(4, "login", "subj-demo-sim-swap", device="dev-demo-emulator")
        no_face = await traffic.decide(5, "profile_change", "subj-demo-no-face")
        assert no_face["outcome"] == "step_up"
        await traffic.client.aclose()

    # 3. Export the lake and read the shadow report.
    lake, report_json = tmp_path / "lake", tmp_path / "shadow-report.json"
    await _cli(database_url, "lake", "export", "--out", str(lake))
    await _cli(
        database_url,
        "policies",
        "shadow-report",
        "--lake",
        str(lake),
        "--review-capacity",
        "5",
        "--json",
        str(report_json),
    )
    report = json.loads(report_json.read_text())
    assert report["shadow_version"] == "policy-v4"
    assert report["active_versions"] == ["policy-v3"]
    assert report["decisions"] == 34
    assert report["kinds"]["more_permissive"] == 0
    assert report["added_reviews_by_reason"] == {
        "NEW_ACCOUNT_PIX_LIMIT": 1,
        "FACE_NOT_ENROLLED": 1,
    }
    # Shadow OTPs the active v3 never checked: the SIM-swap login and the mule's first Pix.
    assert report["sim_skipped"] == 2
    assert report["error_rate"] == "0.0000"
    assert {c["name"]: c["passed"] for c in report["criteria"]} == {
        "days_in_shadow": True,
        "review_capacity": True,
        "p95_latency": True,
        "no_more_permissive": True,
        "shadow_error_rate": True,
    }

    # 4. Promotion is a person's decision; afterwards v4 decides and nothing is shadowed.
    await _cli(database_url, "policies", "activate", "policy-v4", "--approved-by", "po-01")
    async with app_runtime(settings) as runtime:
        traffic = _Traffic(runtime)
        change = await traffic.decide(16, "profile_change")
        assert (change["policy_version"], change["selected_factor"]) == (
            "policy-v4",
            "face_biometrics",
        )
        await traffic.client.aclose()
