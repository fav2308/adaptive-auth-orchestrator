"""Settings guards, the app factory and idempotency edge cases."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from bank_sim.adapters.memory_store import MemoryStore
from bank_sim.application.core import BankContext, BankError, Call, run_idempotent
from bank_sim.config import Settings, UnsafeSettingsError
from bank_sim.domain.models import IdempotencyState
from bank_sim.main import create_app
from tests.conftest import settings_for_tests
from tests.fake_orchestrator import FakeOrchestrator


def test_demo_is_refused_in_production() -> None:
    with pytest.raises(UnsafeSettingsError, match="BANK_DEMO"):
        Settings(environment="production", demo=True).check()


@pytest.mark.parametrize("missing", ["aao_api_key", "device_key", "server_secret"])
def test_public_secrets_are_refused_outside_local(missing: str) -> None:
    values: dict[str, Any] = {
        "environment": "staging",
        "aao_api_key": SecretStr("aao_real"),
        "device_key": SecretStr("d" * 32),
        "server_secret": SecretStr("s" * 32),
    }
    values.pop(missing)
    with pytest.raises(UnsafeSettingsError, match=missing.upper()):
        Settings(**values).check()
    Settings(**{**values, missing: SecretStr("x" * 32)}).check()


def test_the_service_builds_its_own_store_and_client(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(settings_for_tests())
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert len(client.get("/v1/customers").json()) == 5
        # No orchestrator listens here: the bank fails closed.
        answer = client.post(
            "/v1/onboarding/accounts",
            json={
                "identity_id": "synth-01",
                "install_id": "6f7b0b0a-0000-4000-8000-000000000001",
                "device_secret": "A" * 43,
            },
            headers={"Idempotency-Key": "6f7b0b0a-0000-4000-8000-000000000002"},
        )
        assert answer.status_code == 503


async def test_idempotency_in_progress_stale_and_reuse() -> None:
    store = MemoryStore()
    now = datetime(2026, 12, 22, tzinfo=UTC)
    ctx = BankContext(settings=settings_for_tests(), store=store, orchestrator=FakeOrchestrator())  # type: ignore[arg-type]
    ctx.clock = lambda: now
    record, owned = await store.idempotency_begin("s", "k", "f" * 64, now, 30)
    assert owned and record.state is IdempotencyState.IN_PROGRESS

    async def operation(call: Call) -> dict[str, Any]:
        return {"ok": call.started_at.isoformat()}

    # Another request with a different fingerprint while the first runs.
    with pytest.raises(BankError) as reused:
        await run_idempotent(ctx, scope="s", key="k", request={}, operation=operation)
    assert reused.value.code == "IDEMPOTENCY_KEY_REUSED"
    # Same request, still running: 409.
    fresh = MemoryStore()
    ctx.store = fresh
    from bank_sim.domain.ids import request_fingerprint

    fingerprint = request_fingerprint(ctx.secret, "{}")
    await fresh.idempotency_begin("s", "k", fingerprint, now, 30)
    with pytest.raises(BankError) as running:
        await run_idempotent(ctx, scope="s", key="k", request={}, operation=operation)
    assert running.value.code == "IDEMPOTENCY_REQUEST_IN_PROGRESS"
    # Stale: taken over with the first try's event time.
    later = now + timedelta(seconds=31)
    ctx.clock = lambda: later
    answer = await run_idempotent(ctx, scope="s", key="k", request={}, operation=operation)
    assert answer.body == {"ok": now.isoformat()} and not answer.replayed


async def test_an_error_aborts_and_the_retry_runs_again() -> None:
    store = MemoryStore()
    ctx = BankContext(settings=settings_for_tests(), store=store, orchestrator=FakeOrchestrator())  # type: ignore[arg-type]
    calls: list[int] = []

    async def failing(call: Call) -> dict[str, Any]:
        calls.append(1)
        if len(calls) == 1:
            raise BankError(503, "ORCHESTRATOR_UNAVAILABLE", "down")
        return {"n": len(calls)}

    with pytest.raises(BankError):
        await run_idempotent(ctx, scope="s", key="k", request={"a": 1}, operation=failing)
    answer = await run_idempotent(ctx, scope="s", key="k", request={"a": 1}, operation=failing)
    assert answer.body == {"n": 2}
    replay = await run_idempotent(ctx, scope="s", key="k", request={"a": 1}, operation=failing)
    assert replay.replayed and replay.body == {"n": 2}


async def test_memory_seed_is_a_no_op_the_second_time(memory: MemoryStore) -> None:
    from bank_sim.application.seed import seed_rows

    rows = seed_rows(lambda p: "hash")
    assert [await memory.seed_customer(c, o) for c, o in rows] == [0, 0, 0, 0, 0]
