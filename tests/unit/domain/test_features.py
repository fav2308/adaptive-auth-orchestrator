from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from orchestrator.domain.features import (
    FEATURE_SET_VERSION,
    DeviceFeatures,
    FeatureSnapshot,
    SubjectFeatures,
)

AS_OF = datetime(2026, 12, 16, 3, tzinfo=UTC)


def subject(**overrides: Any) -> SubjectFeatures:
    data: dict[str, Any] = {
        "subject_id": "subj-1",
        "as_of": AS_OF,
        "events_24h": 1,
        "events_7d": 2,
        "events_30d": 3,
        "distinct_devices_30d": 1,
        "new_devices_7d": 0,
        "pix_count_24h": 1,
        "pix_total_24h_brl": Decimal("10.00"),
        "pix_count_90d": 2,
        "pix_p95_90d_brl": Decimal("12.00"),
        "profile_changes_7d": 0,
        "credit_requests_7d": 0,
        "last_event_at": AS_OF - timedelta(hours=1),
    }
    data.update(overrides)
    return SubjectFeatures(**data)


def device(**overrides: Any) -> DeviceFeatures:
    data: dict[str, Any] = {
        "device_id": "dev-1",
        "as_of": AS_OF,
        "events_24h": 0,
        "distinct_subjects_30d": 1,
        "credit_requests_7d": 0,
        "first_seen_at": AS_OF - timedelta(days=3),
    }
    data.update(overrides)
    return DeviceFeatures(**data)


def test_valid_features_carry_the_version() -> None:
    assert subject().feature_set_version == FEATURE_SET_VERSION
    assert device().feature_set_version == FEATURE_SET_VERSION


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"events_24h": 3}, "grow with the window"),
        ({"events_30d": 1}, "grow with the window"),
        ({"pix_count_24h": 3}, "cannot exceed"),
        ({"pix_p95_90d_brl": None}, "exactly when"),
        (
            {"pix_count_24h": 0, "pix_total_24h_brl": Decimal(0), "pix_count_90d": 0},
            "exactly when",
        ),
        ({"pix_count_24h": 0}, "must be zero"),
        ({"last_event_at": AS_OF}, "before as_of"),
        ({"pix_total_24h_brl": 1.5}, "never float"),
        ({"events_7d": -1}, "greater than or equal"),
    ],
)
def test_inconsistent_subject_features(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        subject(**overrides)


def test_device_first_seen_before_as_of() -> None:
    with pytest.raises(ValidationError, match="before as_of"):
        device(first_seen_at=AS_OF)


def test_snapshot_members_share_version_and_instant() -> None:
    FeatureSnapshot(as_of=AS_OF, subjects=(subject(),), devices=(device(),))
    later = AS_OF + timedelta(hours=1)
    with pytest.raises(ValidationError, match="share its version"):
        FeatureSnapshot(as_of=later, subjects=(subject(),), devices=())
    with pytest.raises(ValidationError, match="share its version"):
        FeatureSnapshot(
            as_of=AS_OF, subjects=(), devices=(device(feature_set_version="features-v0"),)
        )
