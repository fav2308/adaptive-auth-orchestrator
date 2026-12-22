"""Authentication event: the input of a decision."""

import math
from decimal import Decimal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

from orchestrator.domain.app_signals import AppSignals
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import Channel, UseCase
from orchestrator.domain.primitives import BRL, FROZEN, Identifier

#: Use cases that move money and therefore must carry a value.
VALUE_REQUIRED_USE_CASES: frozenset[UseCase] = frozenset({UseCase.PIX})

#: Coordinates are kept with one decimal (about 11 km): enough to compare with habitual
#: places, too coarse to locate a person (LGPD data minimisation, ADR-0023).
GEO_DECIMALS = 1
_EARTH_RADIUS_KM = 6371.0


class CoarseLocation(BaseModel):
    """Approximate location of an event, rounded to ``GEO_DECIMALS`` on input."""

    model_config = FROZEN

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)

    @field_validator("lat", "lon")
    @classmethod
    def _coarse(cls, value: float) -> float:
        return round(value, GEO_DECIMALS)

    def distance_km(self, other: "CoarseLocation") -> float:
        """Great-circle (haversine) distance."""
        lat1, lon1, lat2, lon2 = map(math.radians, (self.lat, self.lon, other.lat, other.lon))
        a = (
            math.sin((lat2 - lat1) / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
        )
        return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


class AuthEvent(BaseModel):
    """An authentication-relevant event submitted by a consumer.

    ``subject_id`` is a pseudonymous identifier; raw personal data never enters the domain.
    ``network_id`` is a pseudonymous fingerprint of the network (Wi-Fi or carrier) computed by
    the consumer, never an IP address; ``location`` is coarse. Both are optional: without them
    the habitual-context rule simply does not apply.

    ``app_signals`` (ADR-0052) are already mapped into ``location`` and ``network_id`` when
    present. They are left out of every dump (``exclude=True``), so the cadence never reaches
    the audit trail, the lake or the idempotency store; the decision records only the marker
    (``app_signals.audit_marker``).
    """

    model_config = FROZEN

    event_id: UUID
    idempotency_key: Identifier
    context: ConsumptionContext
    channel: Channel
    subject_id: Identifier
    device_id: Identifier
    value_brl: BRL | None = None
    timestamp: AwareDatetime
    network_id: Identifier | None = None
    location: CoarseLocation | None = None
    app_signals: AppSignals | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _value_rules(self) -> "AuthEvent":
        use_case = self.context.use_case
        if use_case in VALUE_REQUIRED_USE_CASES and self.value_brl is None:
            msg = f"value_brl is required for use_case={use_case}"
            raise ValueError(msg)
        if self.value_brl is not None and self.value_brl == Decimal(0):
            msg = "value_brl must be positive when provided"
            raise ValueError(msg)
        return self
