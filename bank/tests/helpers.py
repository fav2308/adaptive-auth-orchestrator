"""Request builders for the bank's tests. SYNTHETIC values only."""

import base64
import hashlib
import secrets
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from tests.conftest import Bank

GEOHASH_SP = "6gyf4"  # a cell in São Paulo
WIFI_HASH = "0123456789abcdef"


def signals(at: datetime, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": "app-signals-v1",
        "source": "device",
        "collected_at": at.isoformat(),
        "typing": {
            "field": "password",
            "sample_size": 3,
            "interval_mean_ms": 180,
            "interval_stdev_ms": 40,
            "pasted": False,
        },
        "touch": {"tap_count": 12, "interval_mean_ms": 600, "interval_stdev_ms": 200},
        "geo": {"geohash": GEOHASH_SP, "permission": "granted"},
        "network": {"kind": "wifi", "wifi_hash": WIFI_HASH},
        "device": {
            "platform": "android",
            "os_major": 14,
            "physical": True,
            "rooted": False,
            "app_version": "1.0.0",
        },
    }
    data.update(overrides)
    return data


class Install:
    """An app install: its id and 32-byte secret (base64url), as the phone keeps them."""

    def __init__(self) -> None:
        self.install_id = uuid4()
        raw = secrets.token_bytes(32)
        self.secret = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
        self.digest = hashlib.sha256(raw).hexdigest()


def login(
    bank: Bank,
    install: Install,
    handle: str = "marina",
    password: str = "2468",
    idem: str | None = None,
    **extra: Any,
) -> Any:
    body = {
        "handle": handle,
        "password": password,
        "install_id": str(install.install_id),
        "device_secret_sha256": install.digest,
        "app_signals": signals(bank.clock.now),
        **extra,
    }
    return bank.post("/v1/sessions", body, key=idem)


def bind(
    bank: Bank, install: Install, handle: str = "marina", password: str = "2468", **extra: Any
) -> Any:
    body = {
        "handle": handle,
        "password": password,
        "install_id": str(install.install_id),
        "device_secret": install.secret,
        "app_signals": signals(bank.clock.now),
        **extra,
    }
    return bank.post("/v1/bindings", body)


def bound_session(bank: Bank, handle: str = "marina") -> tuple[Install, str]:
    """Bind a fresh install (orchestrator allows) and return it with its session token."""
    install = Install()
    answer = bind(bank, install, handle)
    assert answer.status_code == 200, answer.text
    return install, answer.json()["session"]["token"]


def pix(
    bank: Bank,
    token: str,
    amount: Any = "150.00",
    key: str = "+5511555000999",
    idem: str | None = None,
    **extra: Any,
) -> Any:
    body = {
        "key": key,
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
        **extra,
    }
    return bank.post("/v1/pix", body, token=token, key=idem)


def attempt(bank: Bank, challenge_id: str, factor: str, answer: str, token: str) -> Any:
    return bank.post(
        f"/v1/challenges/{challenge_id}/attempts", {"factor": factor, "answer": answer}, token=token
    )


def balance(bank: Bank, token: str) -> str:
    return str(bank.get("/v1/me", token=token).json()["balance_brl"])


def event_id_of(key: str) -> UUID:
    from bank_sim.domain.ids import event_id_for

    return event_id_for(key)
