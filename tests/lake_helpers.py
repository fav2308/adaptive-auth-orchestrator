"""Builds an orchestrator history (decisions and challenges) for lake export tests."""

from typing import Any
from uuid import UUID, uuid4

from orchestrator.adapters.factor_simulators import DEMO_OTP_CODE
from orchestrator.bootstrap import Runtime, Stores, build_runtime
from orchestrator.config import Settings
from orchestrator.domain.enums import FactorType
from tests.factories import make_event

SETTINGS = Settings(sim_device_latency_ms=0, sim_bureau_latency_ms=0)


def runtime_with(stores: Stores | None = None) -> Runtime:
    return build_runtime(SETTINGS, stores=stores)


async def history(runtime: Runtime, decisions: int = 2) -> None:
    """``decisions`` plain decisions plus one step-up with a dispatch and a passed OTP."""
    for i in range(decisions):
        await runtime.decisions.decide(
            make_event(event_id=uuid4(), idempotency_key=f"plain-{uuid4()}", subject_id=f"s-{i}")
        )
    event = make_event(
        event_id=uuid4(), idempotency_key=f"step-{uuid4()}", device_id="dev-demo-emulator"
    )
    decision: Any = (await runtime.decisions.decide(event)).response
    cid = UUID(decision["challenge_id"])
    await runtime.challenges.dispatch("cards-app", cid, f"d-{cid}")
    await runtime.challenges.verify(
        "cards-app", cid, FactorType.OTP_WHATSAPP, DEMO_OTP_CODE, f"v-{cid}"
    )
