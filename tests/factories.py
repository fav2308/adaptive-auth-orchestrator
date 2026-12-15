"""Builders for synthetic domain objects used across tests. Synthetic data only."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import Channel, UseCase
from orchestrator.domain.events import AuthEvent

FIXED_NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
EVENT_ID = UUID("00000000-0000-4000-8000-000000000001")


def make_context(**overrides: Any) -> ConsumptionContext:
    data: dict[str, Any] = {
        "consumer_id": "cards-app",
        "cost_center": "CC-4120",
        "business_unit": "cards",
        "use_case": UseCase.LOGIN,
    }
    data.update(overrides)
    return ConsumptionContext(**data)


def make_event(
    *, use_case: UseCase = UseCase.LOGIN, value_brl: Decimal | None = None, **overrides: Any
) -> AuthEvent:
    data: dict[str, Any] = {
        "event_id": EVENT_ID,
        "idempotency_key": "idem-0001",
        "context": make_context(use_case=use_case),
        "channel": Channel.APP,
        "subject_id": "subj-synthetic-0001",
        "device_id": "dev-synthetic-0001",
        "value_brl": value_brl,
        "timestamp": FIXED_NOW,
    }
    data.update(overrides)
    return AuthEvent(**data)
