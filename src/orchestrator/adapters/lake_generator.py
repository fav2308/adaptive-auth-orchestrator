"""SYNTHETIC lake generator: authentication events with signals and fraud labels (ADR-0013).

Everything here is fictitious. Subjects and devices get random opaque ids (``subj-<hex>``,
``dev-<hex>``) so an id never reveals whether it belongs to an attack. The same
:class:`LakeConfig` always produces the same rows (one ``random.Random(seed)``, no wall clock).

Each row is a past event as the orchestrator would have seen it: the consumption context, the
event, the device and bureau signals returned at that moment (``None`` when the provider was
down) and, in ``label_*`` columns only, the ground truth used by backtests and evals. Agents and
anything that imitates production must never read ``label_*`` columns.

Money is built from integer cents (``Decimal``), never from float.
"""

import math
import random
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, Field

from orchestrator.adapters.consumer_registry_memory import SYNTHETIC_CONSUMERS
from orchestrator.adapters.simulators import stable_unit
from orchestrator.domain.consumer import Consumer
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.enums import Channel, ProviderStatus, UseCase
from orchestrator.domain.events import AuthEvent, CoarseLocation
from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.signals import (
    BureauSignals,
    DeviceSignals,
    KycStatus,
    ProviderOutcome,
    Signals,
)

#: v2: activity weights capped and fewer legitimate phone changes (v1 produced a "legitimate"
#: subject with 15,000 events and 286 devices in 90 days).
#: v3 (ADR-0023): network fingerprint and coarse location per event; subjects have habitual
#: networks and places, attackers come from new ones.
#: v4 (ADR-0026): what the carrier would answer about the SIM.
#: v5 (ADR-0032): whether the subject has a face enrolled; hashed, other columns as in v4.
#: v6: legitimate accounts opened inside the window (sign-ups); the rng draws move, so every
#: column changes against v5.
GENERATOR_VERSION = "synthetic-lake-v6"
#: Most active legitimate subject, relative to the weight floor (Pareto minimum 1).
MAX_ACTIVITY_WEIGHT = 40.0
#: Activity of an account opened inside the window, relative to an older one with the same
#: weight, per day it exists (product owner: "a bit lower"). SYNTHETIC.
NEW_ACCOUNT_ACTIVITY = 0.7
#: Chance that a legitimate event comes from the subject's new phone.
NEW_PHONE_RATE = 0.005
BRASILIA = ZoneInfo("America/Sao_Paulo")
#: Chance that a legitimate event uses a network the subject never used (cafe, hotel, a
#: friend's Wi-Fi), that it happens away from the subject's places (a trip), and that the
#: app sent no network or location at all.
NEW_NETWORK_RATE = 0.08
TRAVEL_RATE = 0.04
NO_CONTEXT_RATE = 0.02
#: Coarse centres of large Brazilian cities (public geography, SYNTHETIC use).
CITIES: tuple[tuple[float, float], ...] = (
    (-23.5, -46.6),
    (-22.9, -43.2),
    (-19.9, -43.9),
    (-15.8, -47.9),
    (-13.0, -38.5),
    (-3.7, -38.5),
    (-8.1, -34.9),
    (-30.0, -51.2),
    (-25.4, -49.3),
    (-3.1, -60.0),
    (-1.5, -48.5),
    (-16.7, -49.3),
    (-22.9, -47.1),
    (-27.6, -48.5),
)

#: Provider names recorded for lake events (same names as the simulators, ADR-0004).
DEVICE_PROVIDER = "device-sim"
BUREAU_PROVIDER = "bureau-sim"
#: Confidence weights of enrichment (application/enrichment.py), mirrored for replay.
_DEVICE_WEIGHT = 0.6
_BUREAU_WEIGHT = 0.4

LEGITIMATE = "legitimate"
ACCOUNT_TAKEOVER = "account_takeover"
SIM_SWAP = "sim_swap"
MULE_ACCOUNT = "mule_account"
CREDIT_ABUSE = "credit_abuse"
#: Attack scenarios and their share of fraud sequences.
ATTACK_MIX: tuple[tuple[str, float], ...] = (
    (ACCOUNT_TAKEOVER, 0.40),
    (SIM_SWAP, 0.15),
    (MULE_ACCOUNT, 0.25),
    (CREDIT_ABUSE, 0.20),
)
SCENARIOS: tuple[str, ...] = (LEGITIMATE, *(name for name, _ in ATTACK_MIX))

#: Hour-of-day weights (Brasília time) of legitimate traffic: quiet at night, busy by day.
_DAY_HOURS = (1, 1, 1, 1, 1, 2, 4, 6, 8, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 8, 6, 4, 2)
#: Attacks lean towards the night.
_NIGHT_HOURS = (6, 6, 6, 6, 5, 4, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 4, 4, 5, 5, 6)


class LakeConfig(BaseModel):
    """Size and shape of a synthetic lake. Defaults approved by the product owner."""

    model_config = FROZEN

    seed: int = 42
    subjects: int = Field(default=50_000, ge=10)
    events: int = Field(default=500_000, ge=100)
    days: int = Field(default=90, ge=1, le=366)
    #: Last day of the window (inclusive), as a Brasília calendar date.
    end_date: date
    #: Share of events that belong to an attack (ground truth ``label_is_fraud``).
    fraud_rate: float = Field(default=0.005, gt=0.0, le=0.2)
    #: Share of events where each provider was down (signal missing, fail-safe paths).
    device_outage_rate: float = Field(default=0.01, ge=0.0, le=0.5)
    bureau_outage_rate: float = Field(default=0.005, ge=0.0, le=0.5)
    #: Carrier SIM check (ADR-0026): share of events with no answer, and share of legitimate
    #: events whose SIM changed in the last 30 days (new phone, lost chip).
    sim_check_outage_rate: float = Field(default=0.005, ge=0.0, le=0.5)
    sim_recent_change_rate: float = Field(default=0.004, ge=0.0, le=0.5)
    #: Face enrollment (ADR-0032): every account opened since onboarding started enrolling a
    #: bureau-checked face has a face (``None``: onboarding never did); of the older accounts,
    #: this share never enrolled one. SYNTHETIC placeholder (product owner, decision D-i).
    face_onboarding_since: AwareDatetime | None = datetime(2026, 12, 17, tzinfo=UTC)
    no_face_rate: float = Field(default=0.05, ge=0.0, le=1.0)
    #: Share of legitimate subjects whose account was opened inside the window: one device
    #: first seen at the opening, one habitual network and place, events only after it.
    #: SYNTHETIC placeholder (product owner, block "new legitimate accounts", decision A).
    new_account_rate: float = Field(default=0.08, ge=0.0, le=0.5)

    @property
    def start(self) -> datetime:
        first = self.end_date - timedelta(days=self.days - 1)
        return datetime.combine(first, time(0), tzinfo=BRASILIA).astimezone(UTC)

    @property
    def end(self) -> datetime:
        """Exclusive end of the window, in UTC."""
        last = self.end_date + timedelta(days=1)
        return datetime.combine(last, time(0), tzinfo=BRASILIA).astimezone(UTC)


#: Column names of the ``auth_events`` lake table, in order (schema in infra/lake.py).
COLUMNS: tuple[str, ...] = (
    "event_id",
    "occurred_at",
    "subject_id",
    "device_id",
    "consumer_id",
    "cost_center",
    "business_unit",
    "use_case",
    "channel",
    "value_brl",
    "device_trust_score",
    "device_is_emulator",
    "device_is_rooted",
    "device_age_days",
    "device_location_mismatch",
    "bureau_kyc_status",
    "bureau_fraud_flags",
    "bureau_account_age_days",
    "network_id",
    "geo_lat",
    "geo_lon",
    "sim_days_since_change",
    "sim_check_up",
    "face_enrolled",
    "label_is_fraud",
    "label_scenario",
    "label_attack_id",
)


@dataclass(frozen=True, slots=True)
class _Device:
    device_id: str
    trust_score: float
    is_emulator: bool
    is_rooted: bool
    #: Age at the start of the window; negative = first seen later.
    age_at_start: int


@dataclass(slots=True)
class _Subject:
    subject_id: str
    kyc_status: KycStatus
    fraud_flags: int
    account_age_at_start: int
    devices: list[_Device]
    #: Consumer used for logins (cards-app or pix-app).
    login_consumer: str
    uses_pix: bool
    uses_credit: bool
    #: Typical Pix amount, in cents (median of a log-normal).
    pix_median_cents: int
    #: Habitual networks (home, work, carrier) and places (coarse cells in one metro area).
    networks: list[str] = field(default_factory=list)
    places: list[tuple[float, float]] = field(default_factory=list)
    #: When the account was opened, if inside the window (``None``: before it).
    opened_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class _Context:
    """Network and coarse location an event came from (``None`` = not sent by the app)."""

    network_id: str | None
    place: tuple[float, float] | None


@dataclass(slots=True)
class _Columns:
    data: dict[str, list[Any]] = field(default_factory=lambda: {c: [] for c in COLUMNS})

    def __len__(self) -> int:
        return len(self.data["event_id"])


@dataclass(frozen=True, slots=True)
class LakeBatch:
    """Generated rows (column lists sorted by ``occurred_at``) and their summary."""

    columns: dict[str, list[Any]]
    config: LakeConfig

    @property
    def rows(self) -> int:
        return len(self.columns["event_id"])

    def scenario_counts(self) -> dict[str, int]:
        counts = Counter(self.columns["label_scenario"])
        return {name: counts.get(name, 0) for name in SCENARIOS}

    def manifest(self) -> dict[str, Any]:
        """Self-description written next to the data; no wall-clock time (reproducible)."""
        attacks = {a for a in self.columns["label_attack_id"] if a is not None}
        return {
            "synthetic": True,
            "generator_version": GENERATOR_VERSION,
            "config": self.config.model_dump(mode="json"),
            "window_utc": [self.config.start.isoformat(), self.config.end.isoformat()],
            "partitioning": "dt = UTC date of occurred_at",
            "rows": self.rows,
            "fraud_rows": sum(self.columns["label_is_fraud"]),
            "attacks": len(attacks),
            "scenarios": self.scenario_counts(),
            "label_columns": [c for c in COLUMNS if c.startswith("label_")],
        }


class _Generator:
    def __init__(self, config: LakeConfig, consumers: Sequence[Consumer]) -> None:
        self.config = config
        self.rng = random.Random(config.seed)  # noqa: S311 - synthetic data, not security
        self.consumers = {c.consumer_id: c for c in consumers}
        self.ids: set[str] = set()
        self.out = _Columns()
        self.window_seconds = int((config.end - config.start).total_seconds())

    # -- identities -------------------------------------------------------------------------
    def _id(self, prefix: str) -> str:
        while True:
            candidate = f"{prefix}-{self.rng.getrandbits(48):012x}"
            if candidate not in self.ids:
                self.ids.add(candidate)
                return candidate

    def _uuid(self) -> str:
        return str(UUID(int=self.rng.getrandbits(128), version=4))

    def _device(self, *, new: bool = False, risky: bool = False) -> _Device:
        rng = self.rng
        if risky:
            return _Device(
                device_id=self._id("dev"),
                trust_score=round(rng.uniform(0.05, 0.5), 3),
                is_emulator=rng.random() < 0.15,
                is_rooted=rng.random() < 0.35,
                age_at_start=0,
            )
        return _Device(
            device_id=self._id("dev"),
            trust_score=round(rng.uniform(0.6, 1.0), 3),
            is_emulator=False,
            is_rooted=rng.random() < 0.01,
            age_at_start=0 if new else rng.randint(1, 1500),
        )

    def _subject(self) -> _Subject:
        rng = self.rng
        kyc = rng.choices((KycStatus.VERIFIED, KycStatus.PENDING, KycStatus.REJECTED), (95, 4, 1))[
            0
        ]
        return _Subject(
            subject_id=self._id("subj"),
            kyc_status=kyc,
            fraud_flags=rng.choices((0, 1, 2), (980, 15, 5))[0],
            account_age_at_start=rng.randint(0, 29)
            if rng.random() < 0.1
            else rng.randint(30, 4000),
            devices=[self._device() for _ in range(rng.choices((1, 2, 3), (70, 25, 5))[0])],
            login_consumer=rng.choice(("cards-app", "pix-app")),
            uses_pix=rng.random() < 0.8,
            uses_credit=rng.random() < 0.3,
            pix_median_cents=int(math.exp(rng.gauss(math.log(15_000), 0.8))),
            networks=[self._id("net") for _ in range(rng.choices((1, 2, 3), (40, 45, 15))[0])],
            places=self._places(rng.choice(CITIES)),
        )

    def _open_in_window(self, subject: _Subject) -> None:
        """Turn ``subject`` into an account opened inside the window: a new phone first seen at
        the opening, one habitual network and place (decision B)."""
        opened = self._instant(_DAY_HOURS)
        subject.opened_at = opened
        subject.account_age_at_start = -self._days_since_start(opened)
        subject.devices = [_first_seen(self._device(new=True), opened, self.config)]
        subject.networks = subject.networks[:1]
        subject.places = subject.places[:1]

    def _activity(self, subject: _Subject) -> float:
        """Weight factor of a subject: lower per day for a new account, and only the days it
        exists in the window."""
        if subject.opened_at is None:
            return 1.0
        left = (self.config.end - subject.opened_at) / (self.config.end - self.config.start)
        return NEW_ACCOUNT_ACTIVITY * left

    def _places(self, city: tuple[float, float]) -> list[tuple[float, float]]:
        """Home and, for most, a second cell nearby (work), all within about 30 km."""
        rng = self.rng
        home = (round(city[0] + rng.choice((-0.1, 0.0, 0.1)), 1), round(city[1], 1))
        if rng.random() < 0.6:
            return [home, (round(home[0], 1), round(home[1] + rng.choice((-0.2, 0.2)), 1))]
        return [home]

    def _away(self, places: Sequence[tuple[float, float]]) -> tuple[float, float]:
        """A city at least ~300 km from every one of ``places``."""
        while True:
            city = self.rng.choice(CITIES)
            if all(abs(city[0] - p[0]) + abs(city[1] - p[1]) > 3 for p in places):
                return city

    def _legit_context(self, subject: _Subject) -> tuple[_Context, bool]:
        """Context of a legitimate event and whether it is a trip."""
        rng = self.rng
        if rng.random() < NO_CONTEXT_RATE:
            return _Context(None, None), False
        if rng.random() < TRAVEL_RATE:
            return _Context(self._id("net"), self._away(subject.places)), True
        network = (
            self._id("net") if rng.random() < NEW_NETWORK_RATE else rng.choice(subject.networks)
        )
        return _Context(network, rng.choice(subject.places)), False

    # -- time and money ---------------------------------------------------------------------
    def _instant(self, hours: Sequence[int], after: datetime | None = None) -> datetime:
        """A random instant in the window whose Brasília hour follows ``hours`` weights.

        ``after``: not before this instant (an account's opening). On the opening day, an hour
        drawn before it moves to the hour after the opening.
        """
        rng = self.rng
        days = self.config.days
        if after is not None:
            days = (self.config.end_date - after.astimezone(BRASILIA).date()).days + 1
        day = self.config.end_date - timedelta(days=rng.randrange(days))
        hour = rng.choices(range(24), hours)[0]
        local = datetime.combine(day, time(hour), tzinfo=BRASILIA)
        local += timedelta(seconds=rng.randrange(3600))
        at = local.astimezone(UTC)
        if after is not None and at < after:
            at = min(after + timedelta(seconds=rng.randrange(3600)), self.config.end - _SECOND)
        return at

    def _cents(self, median_cents: int, sigma: float, low: int, high: int) -> int:
        cents = int(math.exp(self.rng.gauss(math.log(median_cents), sigma)))
        return min(max(cents, low), high)

    def _days_since_start(self, at: datetime) -> int:
        return (at - self.config.start).days

    # -- rows -------------------------------------------------------------------------------
    def _emit(
        self,
        *,
        at: datetime,
        subject: _Subject,
        device: _Device,
        use_case: UseCase,
        consumer_id: str,
        value_cents: int | None,
        location_mismatch: bool,
        scenario: str,
        attack_id: str | None,
        context: _Context,
        channel: Channel | None = None,
    ) -> None:
        if not self.config.start <= at < self.config.end:
            return
        rng = self.rng
        consumer = self.consumers[consumer_id]
        elapsed = self._days_since_start(at)
        device_up = rng.random() >= self.config.device_outage_rate
        bureau_up = rng.random() >= self.config.bureau_outage_rate
        jitter = rng.uniform(-0.05, 0.05)
        row: dict[str, Any] = {
            "event_id": self._uuid(),
            "occurred_at": at,
            "subject_id": subject.subject_id,
            "device_id": device.device_id,
            "consumer_id": consumer.consumer_id,
            "cost_center": consumer.cost_center,
            "business_unit": consumer.business_unit,
            "use_case": use_case.value,
            "channel": (channel or rng.choices((Channel.APP, Channel.WEB), (80, 20))[0]).value,
            "value_brl": None if value_cents is None else Decimal(value_cents) / 100,
            "device_trust_score": (
                min(max(round(device.trust_score + jitter, 3), 0.0), 1.0) if device_up else None
            ),
            "device_is_emulator": device.is_emulator if device_up else None,
            "device_is_rooted": device.is_rooted if device_up else None,
            "device_age_days": max(device.age_at_start + elapsed, 0) if device_up else None,
            "device_location_mismatch": location_mismatch if device_up else None,
            "bureau_kyc_status": subject.kyc_status.value if bureau_up else None,
            "bureau_fraud_flags": subject.fraud_flags if bureau_up else None,
            "bureau_account_age_days": (
                max(subject.account_age_at_start + elapsed, 0) if bureau_up else None
            ),
            "network_id": context.network_id,
            "geo_lat": context.place[0] if context.place else None,
            "geo_lon": context.place[1] if context.place else None,
            **self._sim(scenario),
            "face_enrolled": self._face_enrolled(
                subject, at, max(subject.account_age_at_start + elapsed, 0)
            ),
            "label_is_fraud": scenario != LEGITIMATE,
            "label_scenario": scenario,
            "label_attack_id": attack_id,
        }
        for name, value in row.items():
            self.out.data[name].append(value)

    def _sim(self, scenario: str) -> dict[str, Any]:
        """The carrier's answer for this event. Hashed, not drawn: the other columns of the lake
        stay the same as in synthetic-lake-v3."""
        key = (self.config.seed, "sim", len(self.out.data["event_id"]))
        up = stable_unit(*key, "up") >= self.config.sim_check_outage_rate
        u = stable_unit(*key, "change")
        if scenario == SIM_SWAP:
            days: int | None = 0 if u < 0.7 else 1  # swapped at the carrier hours before
        elif u < self.config.sim_recent_change_rate:
            days = int(u / self.config.sim_recent_change_rate * 30)
        else:
            days = None
        return {"sim_days_since_change": days if up else None, "sim_check_up": up}

    def _face_enrolled(self, subject: _Subject, at: datetime, age_days: int) -> bool:
        """Does the subject have a face enrolled (ADR-0032)? An account opened since onboarding
        enrolled faces always does; an older one did not with ``no_face_rate``, by a hash of the
        subject (the same answer on every event, and the rng draws stay as in v4)."""
        since = self.config.face_onboarding_since
        if since is not None and at - timedelta(days=age_days) >= since:
            return True
        return stable_unit(self.config.seed, "face", subject.subject_id) >= self.config.no_face_rate

    def _legitimate(self, subject: _Subject) -> None:
        rng = self.rng
        at = self._instant(_DAY_HOURS, after=subject.opened_at)
        options: list[tuple[UseCase, int]] = [(UseCase.LOGIN, 55), (UseCase.PROFILE_CHANGE, 2)]
        if subject.uses_pix:
            options.append((UseCase.PIX, 35))
        if subject.uses_credit:
            options.append((UseCase.CREDIT_REQUEST, 5))
        use_case = rng.choices([o for o, _ in options], [w for _, w in options])[0]
        # A legitimate user sometimes shows up on a brand-new phone (false-positive noise).
        if rng.random() < NEW_PHONE_RATE:
            device = _Device(
                device_id=self._id("dev"),
                trust_score=round(rng.uniform(0.5, 1.0), 3),
                is_emulator=False,
                is_rooted=False,
                age_at_start=0,
            )
            device = _first_seen(device, at, self.config)
            subject.devices.append(device)
        else:
            device = rng.choice(subject.devices)
        consumer, value = self._consumer_and_value(subject, use_case)
        context, trip = self._legit_context(subject)
        self._emit(
            at=at,
            subject=subject,
            device=device,
            use_case=use_case,
            consumer_id=consumer,
            value_cents=value,
            location_mismatch=rng.random() < (0.6 if trip else 0.02),
            scenario=LEGITIMATE,
            attack_id=None,
            context=context,
        )

    def _consumer_and_value(self, subject: _Subject, use_case: UseCase) -> tuple[str, int | None]:
        if use_case is UseCase.PIX:
            return "pix-app", self._cents(subject.pix_median_cents, 1.0, 100, 5_000_000)
        if use_case is UseCase.CREDIT_REQUEST:
            return "cards-app", self._cents(300_000, 0.7, 50_000, 5_000_000)
        if use_case is UseCase.PROFILE_CHANGE:
            return "registry-app", None
        return subject.login_consumer, None

    # -- attacks ----------------------------------------------------------------------------
    def _sequence(self, start: datetime, steps: int, max_gap_s: int) -> Iterator[datetime]:
        at = start
        for _ in range(steps):
            yield at
            at += timedelta(seconds=self.rng.randint(20, max_gap_s))

    def _account_takeover(self, victims: Sequence[_Subject], scenario: str) -> None:
        """Takeover of a good account: new risky device, then high-value Pix.

        ``sim_swap`` starts with a profile change from a device that looks clean, which is
        harder to catch than the classic takeover.
        """
        rng = self.rng
        victim = rng.choice(victims)
        attack = self._uuid()
        sim_swap = scenario == SIM_SWAP
        start = self._instant(_NIGHT_HOURS)
        # The attacker's device is first seen when the attack starts.
        device = _first_seen(self._device(new=True, risky=not sim_swap), start, self.config)
        steps: list[UseCase] = [UseCase.PROFILE_CHANGE] if sim_swap else []
        steps += [UseCase.LOGIN] * rng.randint(1, 3)
        if not sim_swap and rng.random() < 0.5:
            steps.append(UseCase.PROFILE_CHANGE)
        steps += [UseCase.PIX] * rng.randint(1, 4)
        # The attacker's own network; often another city, sometimes the victim's own.
        local = rng.random() < (0.5 if sim_swap else 0.15)
        context = _Context(
            self._id("net"), rng.choice(victim.places) if local else self._away(victim.places)
        )
        for at, use_case in zip(self._sequence(start, len(steps), 1500), steps, strict=True):
            consumer, value = self._consumer_and_value(victim, use_case)
            if use_case is UseCase.PIX:
                value = self._cents(600_000, 0.6, 150_000, 3_000_000)
            self._emit(
                at=at,
                subject=victim,
                device=device,
                use_case=use_case,
                consumer_id=consumer,
                value_cents=value,
                location_mismatch=rng.random() < (0.5 if sim_swap else 0.85),
                scenario=scenario,
                attack_id=attack,
                context=context,
            )

    def _mule_account(self) -> None:
        """A fresh account that moves money out in a burst of mid-value Pix."""
        rng = self.rng
        attack = self._uuid()
        start = self._instant(_NIGHT_HOURS)
        mule = self._subject()
        mule.kyc_status = KycStatus.PENDING if rng.random() < 0.6 else KycStatus.VERIFIED
        mule.account_age_at_start = rng.randint(0, 20) - self._days_since_start(start)
        device = replace(mule.devices[0], age_at_start=mule.account_age_at_start)
        steps = [UseCase.LOGIN, *[UseCase.PIX] * rng.randint(5, 15)]
        # The mule's own network and city: habitual for it, but the account has no history.
        context = _Context(mule.networks[0], mule.places[0])
        for at, use_case in zip(self._sequence(start, len(steps), 1800), steps, strict=True):
            value = self._cents(150_000, 0.5, 50_000, 500_000) if use_case is UseCase.PIX else None
            self._emit(
                at=at,
                subject=mule,
                device=device,
                use_case=use_case,
                consumer_id="pix-app",
                value_cents=value,
                location_mismatch=rng.random() < 0.3,
                scenario=MULE_ACCOUNT,
                attack_id=attack,
                context=context,
            )

    def _credit_abuse(self) -> None:
        """A device farm: one emulator or rooted device opens credit for several new accounts."""
        rng = self.rng
        attack = self._uuid()
        start = self._instant(_NIGHT_HOURS)
        farm = _Device(
            device_id=self._id("dev"),
            trust_score=round(rng.uniform(0.2, 0.7), 3),
            is_emulator=rng.random() < 0.7,
            is_rooted=rng.random() < 0.5,
            age_at_start=0,
        )
        farm = _first_seen(farm, start, self.config, age=rng.randint(0, 60))
        context = _Context(self._id("net"), rng.choice(CITIES))
        at = start
        for _ in range(rng.randint(3, 8)):
            subject = self._subject()
            subject.account_age_at_start = rng.randint(0, 45) - self._days_since_start(at)
            subject.fraud_flags = rng.choices((0, 1, 2), (50, 35, 15))[0]
            for when in self._sequence(at, rng.randint(1, 2), 900):
                self._emit(
                    at=when,
                    subject=subject,
                    device=farm,
                    use_case=UseCase.CREDIT_REQUEST,
                    consumer_id="cards-app",
                    value_cents=self._cents(1_500_000, 0.5, 500_000, 5_000_000),
                    location_mismatch=rng.random() < 0.2,
                    scenario=CREDIT_ABUSE,
                    attack_id=attack,
                    context=context,
                    channel=Channel.APP,
                )
                at = when
            at += timedelta(seconds=rng.randint(300, 7200))

    # -- driver -----------------------------------------------------------------------------
    def run(self) -> LakeBatch:
        config, rng = self.config, self.rng
        population = [self._subject() for _ in range(config.subjects)]
        for subject in population:
            if rng.random() < config.new_account_rate:
                self._open_in_window(subject)
        # Heavy-tailed activity, capped: a few subjects generate much of the traffic.
        weights = [
            min(rng.paretovariate(1.5), MAX_ACTIVITY_WEIGHT) * self._activity(s) for s in population
        ]
        # Takeover victims are accounts that existed before the window (simplest honest choice:
        # an attack never starts before its victim's account was opened).
        victims = [s for s in population if s.opened_at is None]

        target_fraud = max(1, round(config.events * config.fraud_rate))
        names = [name for name, _ in ATTACK_MIX]
        shares = [share for _, share in ATTACK_MIX]
        while len(self.out) < target_fraud:
            scenario = rng.choices(names, shares)[0]
            if scenario in (ACCOUNT_TAKEOVER, SIM_SWAP):
                self._account_takeover(victims, scenario)
            elif scenario == MULE_ACCOUNT:
                self._mule_account()
            else:
                self._credit_abuse()

        # Legitimate events always fall inside the window (``_instant``), so the total is exact.
        for subject in rng.choices(population, weights, k=config.events - len(self.out)):
            self._legitimate(subject)
        return LakeBatch(columns=_sorted(self.out.data), config=config)


_SECOND = timedelta(seconds=1)


def _first_seen(device: _Device, at: datetime, config: LakeConfig, age: int = 0) -> _Device:
    """The same device, ``age`` days old at instant ``at``."""
    return replace(device, age_at_start=age - (at - config.start).days)


def _sorted(data: dict[str, list[Any]]) -> dict[str, list[Any]]:
    order = sorted(
        range(len(data["event_id"])),
        key=lambda i: (data["occurred_at"][i], data["event_id"][i]),
    )
    return {name: [values[i] for i in order] for name, values in data.items()}


def generate(config: LakeConfig, consumers: Sequence[Consumer] = SYNTHETIC_CONSUMERS) -> LakeBatch:
    """Generate a synthetic lake. Pure: same config and consumers, same rows."""
    return _Generator(config, consumers).run()


def row_to_event(row: dict[str, Any]) -> tuple[AuthEvent, Signals]:
    """Rebuild the domain event and the signals the orchestrator saw for one lake row.

    Used to replay lake events through the decision core (backtest) and to check that every
    generated row is a valid domain object.
    """
    event = AuthEvent(
        event_id=UUID(str(row["event_id"])),
        idempotency_key=f"lake-{row['event_id']}",
        context=ConsumptionContext(
            consumer_id=row["consumer_id"],
            cost_center=row["cost_center"],
            business_unit=row["business_unit"],
            use_case=UseCase(row["use_case"]),
        ),
        channel=Channel(row["channel"]),
        subject_id=row["subject_id"],
        device_id=row["device_id"],
        value_brl=row["value_brl"],
        timestamp=row["occurred_at"],
        network_id=row.get("network_id"),
        location=(
            CoarseLocation(lat=row["geo_lat"], lon=row["geo_lon"])
            if row.get("geo_lat") is not None and row.get("geo_lon") is not None
            else None
        ),
    )
    device = None
    if row["device_trust_score"] is not None:
        device = DeviceSignals(
            device_id=row["device_id"],
            trust_score=row["device_trust_score"],
            is_emulator=row["device_is_emulator"],
            is_rooted=row["device_is_rooted"],
            device_age_days=row["device_age_days"],
            location_mismatch=row["device_location_mismatch"],
        )
    bureau = None
    if row["bureau_kyc_status"] is not None:
        bureau = BureauSignals(
            kyc_status=KycStatus(row["bureau_kyc_status"]),
            fraud_flags=row["bureau_fraud_flags"],
            account_age_days=row["bureau_account_age_days"],
        )
    providers = tuple(
        ProviderOutcome(
            provider=name,
            status=ProviderStatus.OK if signal is not None else ProviderStatus.ERROR,
            latency_ms=0,
        )
        for name, signal in ((DEVICE_PROVIDER, device), (BUREAU_PROVIDER, bureau))
    )
    confidence = (_DEVICE_WEIGHT if device else 0.0) + (_BUREAU_WEIGHT if bureau else 0.0)
    signals = Signals(
        device=device, bureau=bureau, providers=providers, confidence=round(confidence, 6)
    )
    return event, signals
