from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.domain.consumer import Consumer, ConsumerRejection, validate_context
from orchestrator.domain.enums import UseCase
from orchestrator.domain.errors import ConsumerRejectedError
from tests.factories import make_context


def _consumer(**overrides: Any) -> Consumer:
    data: dict[str, Any] = {
        "consumer_id": "cards-app",
        "cost_center": "CC-4120",
        "business_unit": "cards",
        "allowed_use_cases": frozenset({UseCase.LOGIN}),
        "monthly_budget_brl": Decimal("1000"),
    }
    data.update(overrides)
    return Consumer(**data)


def test_matching_context_is_accepted() -> None:
    consumer = _consumer()
    assert validate_context(make_context(), consumer) is consumer


@pytest.mark.parametrize(
    ("context_overrides", "consumer", "expected"),
    [
        ({}, None, ConsumerRejection.UNKNOWN_CONSUMER),
        ({}, _consumer(active=False), ConsumerRejection.CONSUMER_INACTIVE),
        ({"cost_center": "CC-9999"}, _consumer(), ConsumerRejection.COST_CENTER_MISMATCH),
        ({"business_unit": "other"}, _consumer(), ConsumerRejection.BUSINESS_UNIT_MISMATCH),
        ({"use_case": UseCase.PIX}, _consumer(), ConsumerRejection.USE_CASE_NOT_ALLOWED),
    ],
)
def test_invalid_contexts_are_rejected(
    context_overrides: dict[str, Any], consumer: Consumer | None, expected: ConsumerRejection
) -> None:
    with pytest.raises(ConsumerRejectedError) as exc_info:
        validate_context(make_context(**context_overrides), consumer)
    assert exc_info.value.code == expected
    assert exc_info.value.message


def test_consumer_needs_at_least_one_use_case() -> None:
    with pytest.raises(ValidationError):
        _consumer(allowed_use_cases=frozenset())
