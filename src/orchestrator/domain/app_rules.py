"""App-signal rules of scorer ``rules-v4`` (ADR-0052 §4). Shadow only; pure.

Eight reason codes, each with its own points:

- ``TYPING_CADENCE_ANOMALY``: the event's typing ``interval_mean_ms`` is ``cadence_z_from``
  (3, PM) or more standard deviations away from the customer's baseline for that field, in
  either direction.
- ``TYPING_PASTED_CREDENTIAL``: the password was pasted (PM: scored).
- ``BEHAVIOR_NO_BASELINE``: fewer than K samples (PM: adds points).
- ``BEHAVIOR_BASELINE_UNAVAILABLE``: the baseline store failed, timed out or is not
  configured. Unknown is never safe (ADR-0015 §6): neither of these two can enable a trust rule.
- ``WIFI_NEW_NETWORK``: on Wi-Fi with a hash, and the customer's 90-day history (features)
  does not have that network.
- ``APP_DEVICE_EMULATOR``/``APP_DEVICE_ROOTED``: what the app itself reports. Scored, and they
  switch ``HABITUAL_CONTEXT`` off, but never a hard block (PM). They never replace the device
  provider's ``DEVICE_EMULATOR``/``DEVICE_ROOTED``.
- ``PIX_VELOCITY_1H``: the customer's counted Pix in the last hour (``PixVolumeStore``, the
  orchestrator's own counter, never the phone's). Server-side, so it applies to any Pix.

A missing signal (``null``: permission denied, offline, turned off) adds nothing: it only
keeps the trust rule off (PM, open question 12). The weights are **provisional**, chosen to
sit on the scale of ``rules-v1``/``v2``; ADR-0052 says they come from the backtest.
"""

from dataclasses import dataclass

from pydantic import BaseModel, Field, JsonValue

from orchestrator.domain.app_signals import AppSignals, NetworkKind, TypedField
from orchestrator.domain.behavior_baseline import (
    BASELINE_MIN_SAMPLES,
    CadenceView,
    cadence_z,
    rounded_z,
)
from orchestrator.domain.enums import UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.features import FEATURE_SET_VERSION, SubjectFeatures
from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.scoring import Points

TYPING_CADENCE_ANOMALY = "TYPING_CADENCE_ANOMALY"
TYPING_PASTED_CREDENTIAL = "TYPING_PASTED_CREDENTIAL"
BEHAVIOR_NO_BASELINE = "BEHAVIOR_NO_BASELINE"
BEHAVIOR_BASELINE_UNAVAILABLE = "BEHAVIOR_BASELINE_UNAVAILABLE"
WIFI_NEW_NETWORK = "WIFI_NEW_NETWORK"
APP_DEVICE_EMULATOR = "APP_DEVICE_EMULATOR"
APP_DEVICE_ROOTED = "APP_DEVICE_ROOTED"
PIX_VELOCITY_1H = "PIX_VELOCITY_1H"

#: Every reason code of the app rules, in the order they are evaluated.
APP_REASON_CODES = (
    TYPING_CADENCE_ANOMALY,
    TYPING_PASTED_CREDENTIAL,
    BEHAVIOR_NO_BASELINE,
    BEHAVIOR_BASELINE_UNAVAILABLE,
    WIFI_NEW_NETWORK,
    APP_DEVICE_EMULATOR,
    APP_DEVICE_ROOTED,
    PIX_VELOCITY_1H,
)

#: Window of ``PIX_VELOCITY_1H`` (PM, open question 11).
PIX_VELOCITY_WINDOW_HOURS = 1


class AppSignalRules(BaseModel):
    """Versioned weights and thresholds of the app rules (``*_from`` = fires at or above)."""

    model_config = FROZEN

    #: ``True`` while the weights are placeholders waiting for the backtest (ADR-0052 §4).
    provisional: bool
    # Typing cadence against the baseline
    baseline_min_samples: int = Field(ge=2)
    cadence_z_from: float = Field(gt=0)
    #: Floor of the baseline's standard deviation, in ms, so a very regular customer does not
    #: turn a few milliseconds into an anomaly.
    cadence_min_stdev_ms: int = Field(ge=1)
    typing_cadence_anomaly: Points = Field(ge=0)
    typing_pasted_credential: Points = Field(ge=0)
    behavior_no_baseline: Points = Field(ge=0)
    behavior_baseline_unavailable: Points = Field(ge=0)
    # Context and device
    wifi_new_network: Points = Field(ge=0)
    app_device_emulator: Points = Field(ge=0)
    app_device_rooted: Points = Field(ge=0)
    # Pix velocity
    pix_velocity_1h_from: int = Field(ge=1)
    pix_velocity_1h: Points = Field(ge=0)


@dataclass(frozen=True)
class AppView:
    """What ``rules-v4`` read besides the v3 inputs, for one event.

    ``cadence`` is ``None`` when the event has no typing (nothing was read). ``pix_count_1h``
    is ``None`` when the event is not a Pix or the counter did not answer.
    """

    cadence: CadenceView | None = None
    pix_count_1h: int | None = None


@dataclass(frozen=True)
class AppResult:
    """The rules that fired and the results the audit keeps (never the cadence means)."""

    fired: tuple[tuple[str, Points], ...]
    cadence_z: float | None
    sample_size: int | None
    baseline_count: int | None
    baseline_available: bool | None
    pix_count_1h: int | None

    def section(self, rules: AppSignalRules) -> dict[str, JsonValue]:
        """The ``app_rules`` part of the ``shadow_score`` audit section."""
        return {
            "weights": "provisional" if rules.provisional else "approved",
            "cadence_z": self.cadence_z,
            "sample_size": self.sample_size,
            "baseline_count": self.baseline_count,
            "baseline_available": self.baseline_available,
            "pix_count_1h": self.pix_count_1h,
            "reason_codes": [code for code, points in self.fired if points > 0],
        }


def app_points(
    event: AuthEvent,
    subject: SubjectFeatures | None,
    view: AppView,
    rules: AppSignalRules,
) -> AppResult:
    """The app rules that fired for this event, with their points. Pure.

    ``subject`` is the customer's features when the feature store answered (``None``: not
    available or no history), for ``WIFI_NEW_NETWORK``.
    """
    fired: list[tuple[str, Points]] = []
    signals = event.app_signals
    z: float | None = None
    sample_size = count = available = None
    if signals is not None:
        if signals.typing is not None:
            typing = signals.typing
            sample_size = typing.sample_size
            cadence = view.cadence or CadenceView.unavailable()
            available = cadence.available
            if not cadence.available:
                fired.append((BEHAVIOR_BASELINE_UNAVAILABLE, rules.behavior_baseline_unavailable))
            else:
                count = cadence.count
                if count < rules.baseline_min_samples:
                    fired.append((BEHAVIOR_NO_BASELINE, rules.behavior_no_baseline))
                else:
                    z = rounded_z(
                        cadence_z(
                            typing.interval_mean_ms, cadence.samples, rules.cadence_min_stdev_ms
                        )
                    )
                    if abs(z) >= rules.cadence_z_from:
                        fired.append((TYPING_CADENCE_ANOMALY, rules.typing_cadence_anomaly))
            if typing.pasted and typing.field is TypedField.PASSWORD:
                fired.append((TYPING_PASTED_CREDENTIAL, rules.typing_pasted_credential))
        if _new_wifi(event, signals, subject):
            fired.append((WIFI_NEW_NETWORK, rules.wifi_new_network))
        device = signals.device
        if device is not None and device.physical is False:
            fired.append((APP_DEVICE_EMULATOR, rules.app_device_emulator))
        if device is not None and device.rooted is True:
            fired.append((APP_DEVICE_ROOTED, rules.app_device_rooted))
    pix_count = view.pix_count_1h if event.context.use_case is UseCase.PIX else None
    if pix_count is not None and pix_count >= rules.pix_velocity_1h_from:
        fired.append((PIX_VELOCITY_1H, rules.pix_velocity_1h))
    return AppResult(
        fired=tuple(fired),
        cadence_z=z,
        sample_size=sample_size,
        baseline_count=count,
        baseline_available=available,
        pix_count_1h=pix_count,
    )


def _new_wifi(event: AuthEvent, signals: AppSignals, subject: SubjectFeatures | None) -> bool:
    """On Wi-Fi with a hash, and a known customer's 90-day history lacks the network.

    Without history (unknown customer, store down) it does not fire: those cases already add
    ``SUBJECT_NO_HISTORY``/``FEATURES_UNAVAILABLE`` points, and the trust rule stays off.
    """
    network = signals.network
    return (
        network is not None
        and network.kind is NetworkKind.WIFI
        and network.wifi_hash is not None
        and event.network_id is not None
        and subject is not None
        and subject.feature_set_version == FEATURE_SET_VERSION
        and event.network_id not in subject.networks_90d
    )


#: Provisional values (ADR-0052 §4: weights come from the backtest). Approved by the PM:
#: K = 5, z >= 3, pasted password scored, no-baseline scored, app emulator/root scored and off
#: for the trust rule, Pix count in 1 h. Everything else here is a placeholder.
APP_RULES_V1 = AppSignalRules(
    provisional=True,
    baseline_min_samples=BASELINE_MIN_SAMPLES,
    cadence_z_from=3.0,
    cadence_min_stdev_ms=20,
    typing_cadence_anomaly=20,
    typing_pasted_credential=15,
    behavior_no_baseline=5,
    behavior_baseline_unavailable=10,
    wifi_new_network=5,
    app_device_emulator=30,
    app_device_rooted=10,
    pix_velocity_1h_from=3,
    pix_velocity_1h=20,
)
