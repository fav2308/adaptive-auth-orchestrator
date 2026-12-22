"""Per-customer typing cadence baseline (ADR-0052 §4, decision F). Pure: no I/O.

The baseline keeps the last ``BASELINE_SIZE`` (N) ``interval_mean_ms`` of each customer and
typed field, and is compared from ``min_samples`` (K) samples on, as a z-score. It lives only
in the ``BehaviorBaselineStore`` (Redis), with an idle TTL: the means never reach the audit
trail or the lake (LGPD art. 11, behavioral biometrics; ADR-0052 §7). The audit keeps results
only: ``cadence_z`` (rounded to 0.1), the event's ``sample_size`` and the ``baseline_count``.

What feeds it (PM, 2026-12-22, open question 6): a ``source=device`` event decided ``allow``,
or a ``step_up`` whose challenge passed. Never a deny, a review, a failed or expired challenge,
or a demo scenario event (ADR-0052 §3).
"""

import statistics
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

from orchestrator.domain.app_signals import AppSignals
from orchestrator.domain.enums import Outcome

#: Version of the baseline's key layout and statistic.
BASELINE_VERSION = "cadence-v1"
#: N: samples kept per customer and field (PM, open question 5).
BASELINE_SIZE = 20
#: K: samples needed before a comparison (PM, open question 5).
BASELINE_MIN_SAMPLES = 5
#: A customer's baseline key expires after this long without a new sample (PM, question 15).
BASELINE_IDLE_TTL = timedelta(days=90)


@dataclass(frozen=True)
class CadenceView:
    """What the baseline store answered for one customer and field.

    ``available`` is ``False`` when the store failed, timed out or is not configured: then
    nothing is known (``BEHAVIOR_BASELINE_UNAVAILABLE``, never safe).
    """

    available: bool
    samples: tuple[int, ...] = ()

    @classmethod
    def unavailable(cls) -> "CadenceView":
        return cls(available=False)

    @property
    def count(self) -> int:
        return len(self.samples)


def cadence_z(value: int, samples: tuple[int, ...], min_stdev_ms: int) -> float:
    """z-score of ``value`` against the samples' mean and sample standard deviation.

    The standard deviation is floored at ``min_stdev_ms`` so a very regular baseline (all
    samples equal) does not turn a few milliseconds into an anomaly, and the division is
    always defined. Needs at least two samples.
    """
    if len(samples) < 2:
        msg = "a z-score needs at least two samples"
        raise ValueError(msg)
    mean = statistics.fmean(samples)
    stdev = max(statistics.stdev(samples), float(min_stdev_ms), 1.0)
    return (value - mean) / stdev


def rounded_z(z: float) -> float:
    """``cadence_z`` as the audit keeps it: rounded to 0.1."""
    return round(z, 1)


class BaselineWrite(StrEnum):
    """What to do with an event's sample after the decision is recorded."""

    #: Add it to the baseline now (an ``allow``).
    ADD = "add"
    #: Keep it aside until the step-up's challenge passes.
    HOLD = "hold"


def baseline_write(signals: AppSignals | None, outcome: Outcome) -> BaselineWrite | None:
    """``BaselineWrite.ADD``/``HOLD`` for a sample that may feed the baseline, else ``None``.

    Only measured (``source=device``) typing, not pasted (a pasted input has no cadence of
    the customer's own), from an ``allow`` or a ``step_up``.
    """
    if signals is None or signals.is_scenario or signals.typing is None or signals.typing.pasted:
        return None
    if outcome is Outcome.ALLOW:
        return BaselineWrite.ADD
    if outcome is Outcome.STEP_UP:
        return BaselineWrite.HOLD
    return None
