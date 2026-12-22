"""Scorer v2: the v1 rules plus behavioral features (Phase 3, ADR-0016). Shadow only.

The score is the v1 score (same rules, same weights) plus the points of the behavioral rules
that fired, capped at ``MAX_SCORE``. It stays deterministic and explainable: every point has a
reason code, and the audit trail keeps the exact features it read.

Unknown is not safe (ADR-0015): when the feature store could not answer, ``FEATURES_UNAVAILABLE``
adds points, like a provider outage in v1. A subject or device the store does not know (no
history in the lookback) adds ``*_NO_HISTORY`` points. Weights are SYNTHETIC placeholders, to
be tuned with the backtest (step 5); v2 never decides.

Scorer v3 (ADR-0023) is v2 plus one **trust** rule, ``HABITUAL_CONTEXT``: an event from a
device bound to the subject for a while, on a network already seen with the subject and near a
habitual place *subtracts* points (product decisions: the three conditions, option (i) "reduce,
never guarantee allow"). Strong risk signals switch the reduction off. The score never goes
below 0.

Scorer v4 (ADR-0052) is v3 plus the app-signal rules (``app_rules``): typing cadence against a
per-customer baseline, a pasted password, a new Wi-Fi, the app's own emulator/root flags and
the Pix count in the last hour. The app's emulator/root flags also switch the trust rule off.
Its weights are provisional until the backtest; it replaces v3 as the shadow scorer.
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from pydantic import BaseModel, Field

from orchestrator.domain.app_rules import (
    APP_DEVICE_EMULATOR,
    APP_DEVICE_ROOTED,
    APP_RULES_V1,
    AppResult,
    AppSignalRules,
    AppView,
    app_points,
)
from orchestrator.domain.enums import UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.features import (
    FEATURE_SET_VERSION,
    DeviceFeatures,
    SubjectFeatures,
)
from orchestrator.domain.primitives import FROZEN, VersionLabel
from orchestrator.domain.risk import MAX_SCORE, RiskAssessment
from orchestrator.domain.scoring import RULES_V1, Points, ScoringRules, score
from orchestrator.domain.signals import Signals

Count = int


class BehaviorRules(BaseModel):
    """Versioned weights and thresholds of the behavioral rules (``*_from`` = fires at or above)."""

    model_config = FROZEN

    feature_set_version: VersionLabel = FEATURE_SET_VERSION
    features_unavailable: Points = Field(ge=0)
    subject_no_history: Points = Field(ge=0)
    device_no_history: Points = Field(ge=0)
    # Subject
    velocity_24h_from: Count = Field(ge=1)
    velocity_24h: Points = Field(ge=0)
    many_devices_30d_from: Count = Field(ge=1)
    many_devices_30d: Points = Field(ge=0)
    new_devices_7d_from: Count = Field(ge=1)
    new_devices_7d: Points = Field(ge=0)
    pix_burst_24h_from: Count = Field(ge=1)
    pix_burst_24h: Points = Field(ge=0)
    #: A Pix above ``pix_above_p95_factor`` times the subject's 90-day p95, once there is history.
    pix_above_p95_factor: Decimal = Field(gt=0)
    pix_above_p95_min_history: Count = Field(ge=1)
    pix_above_p95: Points = Field(ge=0)
    #: Pix value with no Pix history in 90 days.
    pix_first_time: Points = Field(ge=0)
    profile_changes_7d_from: Count = Field(ge=1)
    profile_changes_7d: Points = Field(ge=0)
    credit_requests_7d_from: Count = Field(ge=1)
    credit_requests_7d: Points = Field(ge=0)
    # Device
    device_shared_30d_from: Count = Field(ge=2)
    device_shared_30d: Points = Field(ge=0)
    device_credit_7d_from: Count = Field(ge=1)
    device_credit_7d: Points = Field(ge=0)


class HabitualContextRules(BaseModel):
    """The trust rule of v3: ``points`` are subtracted when the context is habitual."""

    model_config = FROZEN

    points: Points = Field(ge=0)
    #: The device was first used by the subject at least this many days before the event.
    bound_device_min_days: int = Field(ge=1)
    #: The event is within this distance of one of the subject's habitual places.
    max_distance_km: float = Field(gt=0)
    use_cases: frozenset[UseCase]
    #: Any of these reason codes switches the reduction off.
    blocked_by: frozenset[str]


class ScoringRulesV2(BaseModel):
    """v1 rules (unchanged) plus behavioral rules, under one version label; v3 adds the
    habitual-context trust rule, v4 the app-signal rules."""

    model_config = FROZEN

    version: VersionLabel
    base: ScoringRules
    behavior: BehaviorRules
    habitual: HabitualContextRules | None = None
    app: AppSignalRules | None = None


RULES_V2 = ScoringRulesV2(
    version="rules-v2",
    base=RULES_V1,
    behavior=BehaviorRules(
        features_unavailable=10,
        subject_no_history=10,
        device_no_history=10,
        velocity_24h_from=10,
        velocity_24h=15,
        many_devices_30d_from=4,
        many_devices_30d=15,
        new_devices_7d_from=2,
        new_devices_7d=20,
        pix_burst_24h_from=4,
        pix_burst_24h=25,
        pix_above_p95_factor=Decimal("3"),
        pix_above_p95_min_history=5,
        pix_above_p95=20,
        pix_first_time=10,
        profile_changes_7d_from=2,
        profile_changes_7d=15,
        credit_requests_7d_from=3,
        credit_requests_7d=20,
        device_shared_30d_from=4,
        device_shared_30d=35,
        device_credit_7d_from=4,
        device_credit_7d=20,
    ),
)


@dataclass(frozen=True)
class FeatureView:
    """What the feature store answered for one event.

    ``available`` is ``False`` when the store failed or timed out: then both are ``None`` and
    nothing is known. With ``available`` ``True``, ``None`` means no history in the lookback.
    """

    available: bool
    subject: SubjectFeatures | None = None
    device: DeviceFeatures | None = None

    @classmethod
    def unavailable(cls) -> "FeatureView":
        return cls(available=False)


def behavior_points(
    event: AuthEvent, features: FeatureView, rules: BehaviorRules
) -> list[tuple[str, Points]]:
    """Behavioral rules that fired for this event, with their points. Pure.

    Features of another feature-set version than the rules expect count as unavailable.
    """
    versions = {f.feature_set_version for f in (features.subject, features.device) if f}
    if not features.available or versions - {rules.feature_set_version}:
        return [("FEATURES_UNAVAILABLE", rules.features_unavailable)]
    fired: list[tuple[str, Points]] = []
    use_case = event.context.use_case
    subject = features.subject
    if subject is None:
        fired.append(("SUBJECT_NO_HISTORY", rules.subject_no_history))
    else:
        if subject.events_24h >= rules.velocity_24h_from:
            fired.append(("VELOCITY_24H", rules.velocity_24h))
        if subject.distinct_devices_30d >= rules.many_devices_30d_from:
            fired.append(("MANY_DEVICES_30D", rules.many_devices_30d))
        if subject.new_devices_7d >= rules.new_devices_7d_from:
            fired.append(("NEW_DEVICES_7D", rules.new_devices_7d))
        if use_case is UseCase.PIX:
            fired.extend(_pix(event, subject, rules))
        if use_case is UseCase.PROFILE_CHANGE and (
            subject.profile_changes_7d >= rules.profile_changes_7d_from
        ):
            fired.append(("PROFILE_CHANGES_7D", rules.profile_changes_7d))
        if use_case is UseCase.CREDIT_REQUEST and (
            subject.credit_requests_7d >= rules.credit_requests_7d_from
        ):
            fired.append(("CREDIT_REQUESTS_7D", rules.credit_requests_7d))
    device = features.device
    if device is None:
        fired.append(("DEVICE_NO_HISTORY", rules.device_no_history))
    else:
        if device.distinct_subjects_30d >= rules.device_shared_30d_from:
            fired.append(("DEVICE_SHARED_30D", rules.device_shared_30d))
        if use_case is UseCase.CREDIT_REQUEST and (
            device.credit_requests_7d >= rules.device_credit_7d_from
        ):
            fired.append(("DEVICE_CREDIT_7D", rules.device_credit_7d))
    return fired


def _pix(
    event: AuthEvent, subject: SubjectFeatures, rules: BehaviorRules
) -> list[tuple[str, Points]]:
    fired: list[tuple[str, Points]] = []
    if subject.pix_count_24h >= rules.pix_burst_24h_from:
        fired.append(("PIX_BURST_24H", rules.pix_burst_24h))
    value = event.value_brl
    if value is None:  # pragma: no cover - a Pix event always carries a value
        return fired
    p95 = subject.pix_p95_90d_brl
    if p95 is None:
        fired.append(("PIX_FIRST_TIME", rules.pix_first_time))
    elif (
        subject.pix_count_90d >= rules.pix_above_p95_min_history
        and value > p95 * rules.pix_above_p95_factor
    ):
        fired.append(("PIX_ABOVE_P95", rules.pix_above_p95))
    return fired


HABITUAL_CONTEXT = "HABITUAL_CONTEXT"


def is_habitual(event: AuthEvent, features: FeatureView, rules: HabitualContextRules) -> bool:
    """Bound device, known network and habitual place, all three. Pure.

    Missing data (no network or location on the event, features unavailable, no history)
    means "not habitual": the reduction never applies on unknowns.
    """
    subject = features.subject
    if (
        not features.available
        or subject is None
        or subject.feature_set_version != FEATURE_SET_VERSION
        or event.context.use_case not in rules.use_cases
        or event.network_id is None
        or event.location is None
    ):
        return False
    first_use = subject.first_use(event.device_id)
    if first_use is None or event.timestamp - first_use < timedelta(
        days=rules.bound_device_min_days
    ):
        return False
    if event.network_id not in subject.networks_90d:
        return False
    location = event.location
    return any(location.distance_km(p) <= rules.max_distance_km for p in subject.places_90d)


def score_v2(
    event: AuthEvent,
    signals: Signals,
    features: FeatureView,
    rules: ScoringRulesV2 = RULES_V2,
    app: AppView | None = None,
) -> RiskAssessment:
    """v1 score plus behavioral points (minus the trust rule in v3), capped to 0..100.
    Pure and deterministic."""
    return score_with_app(event, signals, features, rules, app)[0]


def score_with_app(
    event: AuthEvent,
    signals: Signals,
    features: FeatureView,
    rules: ScoringRulesV2,
    app: AppView | None = None,
) -> tuple[RiskAssessment, AppResult | None]:
    """``score_v2`` and, when the rules have app rules (v4), what they read and fired.

    Without ``app`` the app rules see nothing read: no baseline (unavailable) and no Pix
    count. Pure and deterministic.
    """
    base = score(event, signals, rules.base)
    fired = behavior_points(event, features, rules.behavior)
    app_result = (
        app_points(
            event, features.subject if features.available else None, app or AppView(), rules.app
        )
        if rules.app is not None
        else None
    )
    if app_result is not None:
        fired = [*fired, *app_result.fired]
    codes = [*base.reason_codes, *(code for code, points in fired if points > 0)]
    total = base.score + sum(points for _, points in fired)
    habitual = rules.habitual
    if (
        habitual is not None
        and not habitual.blocked_by.intersection(codes)
        and is_habitual(event, features, habitual)
    ):
        codes.append(HABITUAL_CONTEXT)
        total -= habitual.points
    assessment = RiskAssessment(
        score=min(max(total, 0), MAX_SCORE),
        confidence=base.confidence,
        reason_codes=tuple(codes),
        signals_snapshot=signals,
        scorer_version=rules.version,
    )
    return assessment, app_result


#: v2 plus the habitual-context trust rule (ADR-0023). Values approved by the product owner:
#: device bound for 30+ days, network seen in 90 days, within 50 km of a habitual place;
#: login only; -20 points, off with device tampering or a rejected KYC.
HABITUAL_V3 = HabitualContextRules(
    points=20,
    bound_device_min_days=30,
    max_distance_km=50.0,
    use_cases=frozenset({UseCase.LOGIN}),
    # Product decision: a bureau fraud flag does not cancel the reduction (it still adds
    # its own points); device tampering and a rejected KYC do.
    blocked_by=frozenset({"DEVICE_EMULATOR", "DEVICE_ROOTED", "KYC_REJECTED"}),
)
RULES_V3 = ScoringRulesV2(
    version="rules-v3",
    base=RULES_V2.base,
    behavior=RULES_V2.behavior,
    habitual=HABITUAL_V3,
)

#: v3 plus the app-signal rules (ADR-0052 §4). Shadow only; weights PROVISIONAL pending the
#: backtest (``APP_RULES_V1.provisional``). The app's own emulator/root flags also switch the
#: habitual-context reduction off (PM, open question 9), but never block on their own.
RULES_V4 = ScoringRulesV2(
    version="rules-v4",
    base=RULES_V3.base,
    behavior=RULES_V3.behavior,
    habitual=HABITUAL_V3.model_copy(
        update={"blocked_by": HABITUAL_V3.blocked_by | {APP_DEVICE_EMULATOR, APP_DEVICE_ROOTED}}
    ),
    app=APP_RULES_V1,
)
