"""Behavioral features computed from the lake and served online (PRD §5, ADR-0015).

Features are a versioned set. Each value carries the version and the instant (``as_of``) it
describes, so a decision that uses it can record exactly what it saw. A missing feature means
"unknown" (the subject or device had no history, or the store was unavailable); it must never be
read as "no risk".

Windows end at ``as_of`` (exclusive) and only use events before it, so a feature never sees the
future of the instant it describes.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from orchestrator.domain.events import CoarseLocation
from orchestrator.domain.primitives import BRL, FROZEN, Identifier, VersionLabel

#: v2 (ADR-0023): adds the subject's devices with first use, networks and habitual places.
FEATURE_SET_VERSION = "features-v2"
#: Longest window of the set: only events in [as_of - LOOKBACK, as_of) are read.
LOOKBACK = timedelta(days=90)
#: Lists of the habitual context keep at most this many entries (most recent or frequent).
MAX_CONTEXT_ITEMS = 20
#: A place is habitual after this many events there in the lookback.
MIN_PLACE_EVENTS = 2

Count = int


class DeviceUse(BaseModel):
    """A device the subject used in the lookback, and when for the first time."""

    model_config = FROZEN

    device_id: Identifier
    first_seen_at: AwareDatetime


class SubjectFeatures(BaseModel):
    """History of one subject (pseudonymous id) up to ``as_of``."""

    model_config = FROZEN

    subject_id: Identifier
    feature_set_version: VersionLabel = FEATURE_SET_VERSION
    as_of: AwareDatetime
    events_24h: Count = Field(ge=0)
    events_7d: Count = Field(ge=0)
    events_30d: Count = Field(ge=0)
    distinct_devices_30d: Count = Field(ge=0)
    #: Devices this subject used for the first time (within the lookback) in the last 7 days.
    new_devices_7d: Count = Field(ge=0)
    pix_count_24h: Count = Field(ge=0)
    pix_total_24h_brl: BRL
    pix_count_90d: Count = Field(ge=0)
    #: Nearest-rank 95th percentile of Pix amounts in 90 days (an observed amount, never an
    #: interpolation); ``None`` without Pix.
    pix_p95_90d_brl: BRL | None = None
    profile_changes_7d: Count = Field(ge=0)
    credit_requests_7d: Count = Field(ge=0)
    last_event_at: AwareDatetime
    #: Devices used in the lookback and the first use of each (most recently used first).
    devices_first_seen: tuple[DeviceUse, ...] = Field(default=(), max_length=MAX_CONTEXT_ITEMS)
    #: Networks seen in the lookback (most frequent first).
    networks_90d: tuple[Identifier, ...] = Field(default=(), max_length=MAX_CONTEXT_ITEMS)
    #: Coarse places with at least ``MIN_PLACE_EVENTS`` events in the lookback.
    places_90d: tuple[CoarseLocation, ...] = Field(default=(), max_length=MAX_CONTEXT_ITEMS)

    @model_validator(mode="after")
    def _consistent(self) -> "SubjectFeatures":
        if not self.events_24h <= self.events_7d <= self.events_30d:
            msg = "event counts must grow with the window"
            raise ValueError(msg)
        if self.pix_count_24h > self.pix_count_90d:
            msg = "pix_count_24h cannot exceed pix_count_90d"
            raise ValueError(msg)
        if (self.pix_p95_90d_brl is None) != (self.pix_count_90d == 0):
            msg = "pix_p95_90d_brl is set exactly when there was a Pix in 90 days"
            raise ValueError(msg)
        if self.pix_count_24h == 0 and self.pix_total_24h_brl != Decimal(0):
            msg = "pix_total_24h_brl must be zero without Pix in 24 hours"
            raise ValueError(msg)
        if self.last_event_at >= self.as_of:
            msg = "last_event_at must be before as_of"
            raise ValueError(msg)
        if any(d.first_seen_at >= self.as_of for d in self.devices_first_seen):
            msg = "devices_first_seen must be before as_of"
            raise ValueError(msg)
        return self

    def first_use(self, device_id: str) -> datetime | None:
        """When the subject first used ``device_id`` in the lookback, if it did."""
        return next(
            (d.first_seen_at for d in self.devices_first_seen if d.device_id == device_id), None
        )


class DeviceFeatures(BaseModel):
    """History of one device up to ``as_of``; many subjects on one device suggest a farm."""

    model_config = FROZEN

    device_id: Identifier
    feature_set_version: VersionLabel = FEATURE_SET_VERSION
    as_of: AwareDatetime
    events_24h: Count = Field(ge=0)
    distinct_subjects_30d: Count = Field(ge=0)
    credit_requests_7d: Count = Field(ge=0)
    first_seen_at: AwareDatetime

    @model_validator(mode="after")
    def _consistent(self) -> "DeviceFeatures":
        if self.first_seen_at >= self.as_of:
            msg = "first_seen_at must be before as_of"
            raise ValueError(msg)
        return self


class FeatureSnapshot(BaseModel):
    """One materialization: every subject and device with history in the lookback."""

    model_config = FROZEN

    feature_set_version: VersionLabel = FEATURE_SET_VERSION
    as_of: AwareDatetime
    subjects: tuple[SubjectFeatures, ...]
    devices: tuple[DeviceFeatures, ...]

    @model_validator(mode="after")
    def _same_version_and_instant(self) -> "FeatureSnapshot":
        stamps = {(s.feature_set_version, s.as_of) for s in self.subjects}
        stamps |= {(d.feature_set_version, d.as_of) for d in self.devices}
        if stamps - {(self.feature_set_version, self.as_of)}:
            msg = "every feature of a snapshot must share its version and as_of"
            raise ValueError(msg)
        return self
