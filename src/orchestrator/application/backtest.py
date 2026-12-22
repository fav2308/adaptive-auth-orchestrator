"""Backtest: replay labeled history through scorer + policy candidates (Phase 3, ADR-0017).

Every candidate sees the same events and signals and is decided by the same code as the API
(``evaluate`` with the consumer's override, then ``finalize``). Features are recomputed point in
time at the start of each refresh window (default daily), like a batch materialization, so a
candidate never sees events after its feature ``as_of``. Labels are only used to count.

Costs are estimates at one price instant (default: now) for every candidate: enrichment for
each provider call with a result, plus the expected cost of the chosen factor.

Two views of fraud (ADR-0025):
- *intercepted*: the fraud was not simply allowed (any step-up counts);
- *stopped*: denied, sent to review, or stepped up with a factor that resists the attack in the
  attack x factor matrix. A step-up with a factor the attacker defeats is not a stop.
"""

import hashlib
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, computed_field

from orchestrator.application.enrichment import BILLABLE_STATUSES
from orchestrator.domain.attack_matrix import ATTACK_MATRIX_V1, AttackMatrix
from orchestrator.domain.challenge import DEFAULT_MAX_ATTEMPTS
from orchestrator.domain.consumer import Consumer
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import FactorType, Outcome, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.face_instead_of_review import (
    NOT_FACE,
    eligible,
    face_instead_of_review,
)
from orchestrator.domain.factors import (
    FACE_BUREAU_SPEC,
    FACTOR_CATALOG_V1,
    FactorChoice,
    FactorSpec,
    priced_choice,
)
from orchestrator.domain.features import FEATURE_SET_VERSION
from orchestrator.domain.finalize import finalize
from orchestrator.domain.otp_suspension import (
    OTP_SUSPENDED,
    bureau_selfie_without_face,
    manual_review_without_face,
)
from orchestrator.domain.pix_limit import COUNTED_OUTCOMES, applies, hold_for_review, limit_reason
from orchestrator.domain.policy import Policy, evaluate
from orchestrator.domain.pricing import UnknownPriceError
from orchestrator.domain.primitives import FROZEN
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.scoring import RULES_V1, score
from orchestrator.domain.scoring_v2 import RULES_V2, RULES_V3, RULES_V4, FeatureView, score_v2
from orchestrator.domain.signals import Signals
from orchestrator.domain.sim_check import OTP_FACTORS, sim_check_exclusions
from orchestrator.ports.backtest import BacktestSource, LabeledEvent
from orchestrator.ports.price_catalog import PriceCatalog

_CENTS = Decimal("0.0001")
#: Billable item of each enrichment provider (the simulators of ADR-0004).
ENRICHMENT_ITEMS: Mapping[str, str] = {"device-sim": "device_lookup", "bureau-sim": "bureau_check"}
#: Billable item and provider of the carrier SIM check (ADR-0026).
SIM_CHECK_ITEM: tuple[str, str] = ("sim_swap_check", "sim-swap-sim")


@dataclass(frozen=True)
class Scorer:
    version: str
    uses_features: bool
    run: Callable[[AuthEvent, Signals, FeatureView], RiskAssessment]


SCORERS: Mapping[str, Scorer] = {
    "rules-v1": Scorer("rules-v1", False, lambda e, s, _f: score(e, s, RULES_V1)),
    "rules-v2": Scorer("rules-v2", True, lambda e, s, f: score_v2(e, s, f, RULES_V2)),
    "rules-v3": Scorer("rules-v3", True, lambda e, s, f: score_v2(e, s, f, RULES_V3)),
    # ADR-0052: the lake has no app signals, baseline or live Pix count yet, so v4's app rules
    # see nothing and v4 scores like v3 here until the generator gets app signals.
    "rules-v4": Scorer("rules-v4", True, lambda e, s, f: score_v2(e, s, f, RULES_V4)),
}


@dataclass(frozen=True)
class Candidate:
    scorer: Scorer
    policy: Policy

    @property
    def name(self) -> str:
        return f"{self.scorer.version}+{self.policy.version}"


class Metrics(BaseModel):
    """Counts for one segment; rates are derived.

    Derived values are written to JSON and ignored when it is read back, so a saved report
    loads again (later agents and evals read them).
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    events: int
    fraud_events: int
    legit_events: int
    fraud_allowed: int
    fraud_step_up: int
    fraud_denied: int
    fraud_review: int
    legit_allowed: int
    legit_step_up: int
    legit_denied: int
    legit_review: int
    attacks: int
    attacks_intercepted: int
    fraud_value_brl: Decimal
    fraud_value_allowed_brl: Decimal
    enrichment_cost_brl: Decimal
    factor_cost_brl: Decimal
    #: Factor chosen when a fraud was stepped up (a SIM swap defeats SMS OTP, for example).
    fraud_step_up_factors: dict[str, int]
    #: Factor asked of legitimate users (the Pix security floor asks at least a password).
    legit_step_up_factors: dict[str, int]
    #: Sum of the friction legitimate users felt: the factor's friction (0-5), 5 for a deny or
    #: a manual review.
    legit_friction_points: int
    #: Fraud denied, reviewed or stepped up with a factor that resists the attack (ADR-0025).
    #: Defaults keep reports saved before the attack matrix loadable.
    fraud_stopped: int = 0
    attacks_stopped: int = 0
    #: Fraud value allowed plus the value stepped up with a factor the attacker defeats.
    fraud_value_unstopped_brl: Decimal = Decimal(0)
    #: OTP suspensions after a failed face on a profile change, and legitimate events moved
    #: off OTP because of one (ADR-0027). Defaults keep older reports loadable.
    otp_suspensions: int = 0
    legit_otp_suspended_events: int = 0
    #: Pix held for review by the new-account limit (ADR-0028), all and legitimate only.
    pix_limit_reviews: int = 0
    legit_pix_limit_reviews: int = 0
    #: Score-band reviews swapped for face on a bureau-checked face (ADR-0031), all and
    #: legitimate only. Defaults keep older reports loadable.
    reviews_swapped_for_face: int = 0
    legit_reviews_swapped_for_face: int = 0
    #: Customers without a face (ADR-0032) on a use case that needs one: sent to review, or
    #: asked for a bureau selfie (ADR-0031, decision C), and the selfies that failed for good
    #: (manual review). All and legitimate only. Defaults keep older reports loadable.
    face_not_enrolled_reviews: int = 0
    legit_face_not_enrolled_reviews: int = 0
    bureau_selfies: int = 0
    legit_bureau_selfies: int = 0
    bureau_selfie_failures: int = 0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fraud_intercept_rate(self) -> float | None:
        return _rate(self.fraud_events - self.fraud_allowed, self.fraud_events)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def attack_intercept_rate(self) -> float | None:
        return _rate(self.attacks_intercepted, self.attacks)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fraud_stop_rate(self) -> float | None:
        return _rate(self.fraud_stopped, self.fraud_events)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def attack_stop_rate(self) -> float | None:
        return _rate(self.attacks_stopped, self.attacks)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def legit_friction_rate(self) -> float | None:
        return _rate(self.legit_events - self.legit_allowed, self.legit_events)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def legit_mean_friction(self) -> float | None:
        """Average friction per legitimate event, 0 (invisible) to 5."""
        return _rate(self.legit_friction_points, self.legit_events)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cost_per_1k_events_brl(self) -> Decimal | None:
        if not self.events:
            return None
        total = self.enrichment_cost_brl + self.factor_cost_brl
        return (total * 1000 / self.events).quantize(_CENTS)


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


@dataclass
class _Tally:
    counts: Counter[str] = field(default_factory=Counter)
    factors: Counter[str] = field(default_factory=Counter)
    legit_factors: Counter[str] = field(default_factory=Counter)
    legit_friction: int = 0
    attacks: set[str] = field(default_factory=set)
    attacks_hit: set[str] = field(default_factory=set)
    attacks_stopped: set[str] = field(default_factory=set)
    fraud_value: Decimal = Decimal(0)
    fraud_value_allowed: Decimal = Decimal(0)
    fraud_value_unstopped: Decimal = Decimal(0)
    enrichment: Decimal = Decimal(0)
    factor_cost: Decimal = Decimal(0)

    def add(
        self,
        item: LabeledEvent,
        decision: Decision,
        choice: FactorChoice | None,
        matrix: AttackMatrix,
        *,
        bureau_checked: bool = False,
    ) -> None:
        outcome = decision.outcome
        kind = "fraud" if item.is_fraud else "legit"
        self.counts["events"] += 1
        self.counts[f"{kind}_events"] += 1
        self.counts[f"{kind}_{_OUTCOME_KEY[outcome]}"] += 1
        self.factor_cost += choice.expected_cost_brl if choice else Decimal(0)
        factor = decision.selected_factor
        if not item.is_fraud:
            if factor is not None:
                self.legit_factors[factor.value] += 1
            if choice is not None:
                self.legit_friction += choice.spec.friction
            elif outcome in _BLOCKING:
                self.legit_friction += MAX_FRICTION
            return
        value = item.event.value_brl or Decimal(0)
        self.fraud_value += value
        if outcome is Outcome.ALLOW:
            self.fraud_value_allowed += value
        if factor is not None:
            self.factors[factor.value] += 1
        stopped = outcome in _BLOCKING or (
            outcome is Outcome.STEP_UP
            and factor is not None
            and matrix.resists(item.scenario, factor, bureau_checked=bureau_checked)
        )
        if stopped:
            self.counts["fraud_stopped"] += 1
        else:
            self.fraud_value_unstopped += value
        if item.attack_id is not None:
            self.attacks.add(item.attack_id)
            if outcome is not Outcome.ALLOW:
                self.attacks_hit.add(item.attack_id)
            if stopped:
                self.attacks_stopped.add(item.attack_id)

    def metrics(self) -> Metrics:
        c = self.counts
        return Metrics(
            **{
                key: c[key]
                for key in (
                    "events",
                    "fraud_events",
                    "legit_events",
                    "fraud_allowed",
                    "fraud_step_up",
                    "fraud_denied",
                    "fraud_review",
                    "legit_allowed",
                    "legit_step_up",
                    "legit_denied",
                    "legit_review",
                    "fraud_stopped",
                    "otp_suspensions",
                    "legit_otp_suspended_events",
                    "pix_limit_reviews",
                    "legit_pix_limit_reviews",
                    "reviews_swapped_for_face",
                    "legit_reviews_swapped_for_face",
                    "face_not_enrolled_reviews",
                    "legit_face_not_enrolled_reviews",
                    "bureau_selfies",
                    "legit_bureau_selfies",
                    "bureau_selfie_failures",
                )
            },
            attacks_stopped=len(self.attacks_stopped),
            fraud_value_unstopped_brl=self.fraud_value_unstopped.quantize(_CENTS),
            attacks=len(self.attacks),
            attacks_intercepted=len(self.attacks_hit),
            fraud_value_brl=self.fraud_value.quantize(_CENTS),
            fraud_value_allowed_brl=self.fraud_value_allowed.quantize(_CENTS),
            enrichment_cost_brl=self.enrichment.quantize(_CENTS),
            factor_cost_brl=self.factor_cost.quantize(_CENTS),
            fraud_step_up_factors=dict(sorted(self.factors.items())),
            legit_step_up_factors=dict(sorted(self.legit_factors.items())),
            legit_friction_points=self.legit_friction,
        )


MAX_FRICTION = 5
#: Verification attempts of a challenge.
_FACE_ATTEMPTS = DEFAULT_MAX_ATTEMPTS


def _stable_unit(*parts: object) -> float:
    """A reproducible float in [0, 1) from the parts (the replay must be deterministic)."""
    digest = hashlib.sha256(":".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


#: Account-age segments of the report (ADR-0033): younger than the scorer's new-account
#: threshold and the new-account Pix limit (30 days), older, or unknown (bureau down).
NEW_ACCOUNT_DAYS = 30
AGE_SEGMENTS: tuple[str, ...] = ("under_30_days", "30_days_or_more", "unknown")


def account_age_segment(item: LabeledEvent) -> str:
    bureau = item.signals.bureau
    if bureau is None or bureau.account_age_days is None:
        return "unknown"
    return "under_30_days" if bureau.account_age_days < NEW_ACCOUNT_DAYS else "30_days_or_more"


_BLOCKING = frozenset({Outcome.DENY, Outcome.MANUAL_REVIEW})
_OUTCOME_KEY: Mapping[Outcome, str] = {
    Outcome.ALLOW: "allowed",
    Outcome.STEP_UP: "step_up",
    Outcome.DENY: "denied",
    Outcome.MANUAL_REVIEW: "review",
}


class CandidateReport(BaseModel):
    model_config = FROZEN

    name: str
    scorer_version: str
    policy_version: str
    overall: Metrics
    by_use_case: dict[str, Metrics]
    by_scenario: dict[str, Metrics]
    #: By the bureau's account age (ADR-0033): ``AGE_SEGMENTS``. Empty in older reports.
    by_account_age: dict[str, Metrics] = {}


class BacktestReport(BaseModel):
    model_config = FROZEN

    start: AwareDatetime
    end: AwareDatetime
    refresh_hours: int
    feature_set_version: str
    price_version: str
    #: Empty in reports saved before ADR-0025.
    attack_matrix_version: str = ""
    #: Counterfactual face-bureau go-live (ADR-0031): accounts opened from then on have a
    #: bureau-checked face. ``None``: no account has one (the bureau is not live yet).
    face_bureau_since: AwareDatetime | None = None
    events: int
    candidates: list[CandidateReport]


@dataclass(frozen=True, slots=True)
class Replayed:
    """One replayed decision, for observers of the replay (e.g. the review load, ADR-0034)."""

    candidate: str
    item: LabeledEvent
    decision: Decision
    #: Ends with a person: sent to manual review, or a failed bureau selfie (ADR-0031).
    to_review: bool
    #: The score behind the decision (the evals build decision facts from it, ADR-0036).
    assessment: RiskAssessment | None = None


@dataclass
class _Run:
    candidate: Candidate
    #: Subjects whose OTP is suspended in this replay (ADR-0027).
    suspended: set[str] = field(default_factory=set)
    #: Subjects who enrolled a face with a bureau selfie in this replay (ADR-0031).
    enrolled: set[str] = field(default_factory=set)
    #: Counted Pix per subject, oldest first, for the new-account limit (ADR-0028).
    pix: defaultdict[str, deque[tuple[datetime, Decimal]]] = field(
        default_factory=lambda: defaultdict(deque)
    )
    overall: _Tally = field(default_factory=_Tally)
    by_use_case: defaultdict[str, _Tally] = field(default_factory=lambda: defaultdict(_Tally))
    by_scenario: defaultdict[str, _Tally] = field(default_factory=lambda: defaultdict(_Tally))
    by_account_age: defaultdict[str, _Tally] = field(default_factory=lambda: defaultdict(_Tally))

    def report(self) -> CandidateReport:
        return CandidateReport(
            name=self.candidate.name,
            scorer_version=self.candidate.scorer.version,
            policy_version=self.candidate.policy.version,
            overall=self.overall.metrics(),
            by_use_case={k: t.metrics() for k, t in sorted(self.by_use_case.items())},
            by_scenario={k: t.metrics() for k, t in sorted(self.by_scenario.items())},
            by_account_age={
                k: t.metrics() for k in AGE_SEGMENTS if (t := self.by_account_age.get(k))
            },
        )


@dataclass(frozen=True)
class Backtester:
    source: BacktestSource
    consumers: Iterable[Consumer]
    prices: PriceCatalog
    factor_catalog: tuple[FactorSpec, ...] = FACTOR_CATALOG_V1
    attack_matrix: AttackMatrix = ATTACK_MATRIX_V1
    #: Counterfactual face-bureau go-live (ADR-0031), see ``bureau_checked``.
    face_bureau_since: datetime | None = None
    #: The bureau selfie offered to a customer without a face (ADR-0031, decision C).
    bureau_spec: FactorSpec = FACE_BUREAU_SPEC
    enrichment_items: Mapping[str, str] = field(default_factory=lambda: dict(ENRICHMENT_ITEMS))
    #: Called with every replayed decision; never changes the replay.
    observer: Callable[[Replayed], None] | None = None

    def run(
        self,
        candidates: Iterable[Candidate],
        start: datetime,
        end: datetime,
        *,
        refresh: timedelta = timedelta(days=1),
        priced_at: datetime,
    ) -> BacktestReport:
        """Replay ``[start, end)``; features are recomputed at each ``refresh`` boundary."""
        runs = [_Run(c) for c in candidates]
        if not runs:
            msg = "at least one candidate is required"
            raise ValueError(msg)
        if refresh <= timedelta(0) or end <= start:
            msg = "refresh must be positive and end after start"
            raise ValueError(msg)
        consumers = {c.consumer_id: c for c in self.consumers}
        unit_costs = {
            spec.factor: self.prices.price_for(spec.factor, spec.provider, priced_at)
            for spec in self.factor_catalog
        }
        factor_costs = {factor: entry.unit_cost_brl for factor, entry in unit_costs.items()}
        enrichment_prices = {
            provider: self.prices.price_for(item, provider, priced_at).unit_cost_brl
            for provider, item in self.enrichment_items.items()
        }
        sim_price = (
            self.prices.price_for(*SIM_CHECK_ITEM, priced_at).unit_cost_brl
            if any(r.candidate.policy.sim_check for r in runs)
            else Decimal(0)
        )
        selfie = self._bureau_selfie(runs, priced_at)
        needs_features = any(r.candidate.scorer.uses_features for r in runs)
        total = 0
        window = start
        while window < end:
            window_end = min(window + refresh, end)
            items = self.source.events(window, window_end)
            total += len(items)
            views = self._views(window, items) if needs_features and items else {}
            for item in items:
                enrichment = self._enrichment_cost(item.signals, enrichment_prices)
                view = views.get(item.event.event_id, FeatureView(available=True))
                for run in runs:
                    self._decide(
                        run, item, view, consumers, factor_costs, enrichment, sim_price, selfie
                    )
            window = window_end
        prices_used = {entry.price_version for entry in unit_costs.values()}
        return BacktestReport(
            start=start,
            end=end,
            refresh_hours=int(refresh.total_seconds() // 3600),
            feature_set_version=FEATURE_SET_VERSION,
            price_version=",".join(sorted(prices_used)),
            attack_matrix_version=self.attack_matrix.version,
            face_bureau_since=self.face_bureau_since,
            events=total,
            candidates=[r.report() for r in runs],
        )

    def _views(self, as_of: datetime, items: Iterable[LabeledEvent]) -> dict[UUID, FeatureView]:
        items = list(items)
        snapshot = self.source.features(
            as_of, {i.event.subject_id for i in items}, {i.event.device_id for i in items}
        )
        subjects = {s.subject_id: s for s in snapshot.subjects}
        devices = {d.device_id: d for d in snapshot.devices}
        return {
            i.event.event_id: FeatureView(
                available=True,
                subject=subjects.get(i.event.subject_id),
                device=devices.get(i.event.device_id),
            )
            for i in items
        }

    def _bureau_selfie(self, runs: Iterable[_Run], at: datetime) -> FactorChoice | None:
        """The priced bureau selfie, if a candidate offers it; no price yet keeps the review."""
        if not any(r.candidate.policy.bureau_selfie for r in runs):
            return None
        spec = self.bureau_spec
        try:
            price = self.prices.price_for(spec.factor, spec.provider, at)
        except UnknownPriceError:
            return None
        return priced_choice(spec, price.unit_cost_brl)

    def _enrichment_cost(self, signals: Signals, prices: Mapping[str, Decimal]) -> Decimal:
        return sum(
            (prices[o.provider] for o in signals.providers if o.status in BILLABLE_STATUSES),
            Decimal(0),
        )

    def _decide(
        self,
        run: _Run,
        item: LabeledEvent,
        view: FeatureView,
        consumers: Mapping[str, Consumer],
        factor_costs: Mapping[FactorType, Decimal],
        enrichment: Decimal,
        sim_price: Decimal,
        selfie: FactorChoice | None = None,
    ) -> None:
        event = item.event
        checked = self._checked(run, item)
        consumer = consumers.get(event.context.consumer_id)
        override = consumer.override_for(event.context.use_case) if consumer else None
        assessment = run.candidate.scorer.run(event, item.signals, view)
        result = evaluate(event, assessment, run.candidate.policy, override=override)
        decision, choice = finalize(event, assessment, result, self.factor_catalog, factor_costs)
        swapped = (
            eligible(
                run.candidate.policy.face_instead_of_review,
                event.context.use_case,
                result,
                assessment.reason_codes,
            )
            and checked
        )
        if swapped:
            result = face_instead_of_review(result)
            decision, choice = finalize(
                event, assessment, result, self.factor_catalog, factor_costs, excluded=NOT_FACE
            )
        held = self._pix_limit(run, item, decision)
        limited = held is not decision
        if limited:
            decision, choice = held, None
        excluded: frozenset[FactorType] = frozenset()
        reasons: tuple[str, ...] = ()
        moved_off_otp = False
        if event.subject_id in run.suspended and decision.selected_factor in OTP_FACTORS:
            excluded, reasons, moved_off_otp = OTP_FACTORS, (OTP_SUSPENDED,), True
            decision, choice = finalize(
                event,
                assessment,
                result,
                self.factor_catalog,
                factor_costs,
                excluded=excluded,
                extra_reasons=reasons,
            )
        rule = run.candidate.policy.sim_check
        if rule is not None and decision.selected_factor in OTP_FACTORS:
            if item.sim is not None:
                enrichment += sim_price
            sim_excluded, reason = sim_check_exclusions(rule, item.sim)
            if reason is not None:
                decision, choice = finalize(
                    event,
                    assessment,
                    result,
                    self.factor_catalog,
                    factor_costs,
                    excluded=excluded | sim_excluded,
                    extra_reasons=(*reasons, reason),
                )
        decision, choice, no_face = self._without_face(run, item, decision, choice, selfie)
        selfie_failed = no_face == "selfie" and not self._selfie_outcome(run, item)
        suspended_now = self._face_outcome(run, item, decision, checked=checked)
        if (
            event.context.use_case is UseCase.PIX
            and event.value_brl is not None
            and decision.outcome in COUNTED_OUTCOMES
        ):
            run.pix[event.subject_id].append((event.timestamp, event.value_brl))
        for tally in (
            run.overall,
            run.by_use_case[event.context.use_case.value],
            run.by_scenario[item.scenario],
            run.by_account_age[account_age_segment(item)],
        ):
            tally.enrichment += enrichment
            tally.add(item, decision, choice, self.attack_matrix, bureau_checked=checked)
            tally.counts["otp_suspensions"] += suspended_now
            tally.counts["legit_otp_suspended_events"] += moved_off_otp and not item.is_fraud
            tally.counts["pix_limit_reviews"] += limited
            tally.counts["legit_pix_limit_reviews"] += limited and not item.is_fraud
            tally.counts["reviews_swapped_for_face"] += swapped
            tally.counts["legit_reviews_swapped_for_face"] += swapped and not item.is_fraud
            legit = not item.is_fraud
            tally.counts["face_not_enrolled_reviews"] += no_face == "review"
            tally.counts["legit_face_not_enrolled_reviews"] += no_face == "review" and legit
            tally.counts["bureau_selfies"] += no_face == "selfie"
            tally.counts["legit_bureau_selfies"] += no_face == "selfie" and legit
            tally.counts["bureau_selfie_failures"] += selfie_failed
        if self.observer is not None:
            to_review = decision.outcome is Outcome.MANUAL_REVIEW or selfie_failed
            self.observer(Replayed(run.candidate.name, item, decision, to_review, assessment))

    def bureau_checked(self, item: LabeledEvent) -> bool:
        """Was the subject's face checked against the bureau when the account was opened?

        Onboarding enrolls the face, so the account's opening date (event time minus the
        bureau's account age) decides: opened on or after ``face_bureau_since``. Unknown age
        (bureau down) counts as not checked: the matrix then judges as in v1 (fail safe).
        """
        bureau = item.signals.bureau
        if self.face_bureau_since is None or bureau is None or bureau.account_age_days is None:
            return False
        opened = item.event.timestamp - timedelta(days=bureau.account_age_days)
        return opened >= self.face_bureau_since

    def _checked(self, run: _Run, item: LabeledEvent) -> bool:
        """A bureau-checked face: from onboarding, or enrolled by a bureau selfie in this run."""
        return self.bureau_checked(item) or item.event.subject_id in run.enrolled

    def has_face(self, run: _Run, item: LabeledEvent) -> bool:
        """Does the subject have a face enrolled? The lake says so (ADR-0032); an account with a
        bureau-checked face has one by definition, and so does one enrolled in this run."""
        return item.face_enrolled or self._checked(run, item)

    def _without_face(
        self,
        run: _Run,
        item: LabeledEvent,
        decision: Decision,
        choice: FactorChoice | None,
        selfie: FactorChoice | None,
    ) -> tuple[Decision, FactorChoice | None, str | None]:
        """The face enrollment rule (ADR-0027) and the bureau selfie (ADR-0031) for a customer
        without a face, as in the decision service. Returns the third element ``"review"`` or
        ``"selfie"`` when the rule changed the decision."""
        policy = run.candidate.policy
        rule, use_case = policy.face_enrollment, item.event.context.use_case
        if (
            rule is None
            or decision.selected_factor is not FactorType.FACE_BIOMETRICS
            or use_case not in rule.manual_review_without_face
            or self.has_face(run, item)
        ):
            return decision, choice, None
        offer = policy.bureau_selfie
        if selfie is None or offer is None or use_case not in offer.use_cases:
            return manual_review_without_face(decision), None, "review"
        return bureau_selfie_without_face(decision), selfie, "selfie"

    def _selfie_outcome(self, run: _Run, item: LabeledEvent) -> bool:
        """Simulate the bureau selfie's end, like ``_face_outcome``: the attacker fails when the
        matrix says the selfie resists; anyone else fails for good only if every attempt fails.
        A pass enrolls the face (bureau-checked); a failure goes to manual review and leaves
        OTP alone (only face 1:1 suspends it, ADR-0027)."""
        if item.is_fraud and self.attack_matrix.resists(item.scenario, self.bureau_spec.factor):
            return False
        fail_for_good = (1 - self.bureau_spec.expected_success_rate) ** _FACE_ATTEMPTS
        if _stable_unit(item.event.event_id, "bureau-selfie") < fail_for_good:
            return False
        run.enrolled.add(item.event.subject_id)
        return True

    @staticmethod
    def _pix_limit(run: _Run, item: LabeledEvent, decision: Decision) -> Decision:
        """The new-account Pix limit (ADR-0028) on the replay's own rolling window."""
        rule = run.candidate.policy.new_account_pix_limit
        event = item.event
        bureau = item.signals.bureau
        age = bureau.account_age_days if bureau else None
        if rule is None or event.value_brl is None or not applies(rule, event, age):
            return decision
        window = run.pix[event.subject_id]
        since = event.timestamp - timedelta(hours=rule.window_hours)
        while window and window[0][0] <= since:
            window.popleft()
        total = sum((value for _, value in window), Decimal(0))
        reason = limit_reason(rule, event.value_brl, total)
        return decision if reason is None else hold_for_review(decision, reason)

    def _face_outcome(
        self, run: _Run, item: LabeledEvent, decision: Decision, *, checked: bool
    ) -> bool:
        """Simulate the face challenge's end and its effect on OTP (ADR-0027).

        The attacker fails face when the matrix says face resists the attack; the customer
        (or an attacker face does not stop) fails it for good only if all attempts fail, with
        the factor's success rate per attempt, decided by a stable hash of the event. Returns
        whether this event suspended OTP. ``checked``: the face is bureau-checked.
        """
        if decision.selected_factor is not FactorType.FACE_BIOMETRICS:
            return False
        subject = item.event.subject_id
        if item.is_fraud and self.attack_matrix.resists(
            item.scenario, FactorType.FACE_BIOMETRICS, bureau_checked=checked
        ):
            passed = False
        else:
            spec = next(s for s in self.factor_catalog if s.factor is FactorType.FACE_BIOMETRICS)
            fail_for_good = (1 - spec.expected_success_rate) ** _FACE_ATTEMPTS
            passed = _stable_unit(item.event.event_id) >= fail_for_good
        if passed:
            run.suspended.discard(subject)
            return False
        rule = run.candidate.policy.otp_suspension
        if (
            rule is None
            or subject in run.suspended
            or item.event.context.use_case not in rule.on_face_failure
        ):
            return False
        run.suspended.add(subject)
        return True


_ROWS: tuple[tuple[str, str, str], ...] = (
    ("fraud_stop_rate", "Fraud events stopped (attack matrix)", "rate"),
    ("attack_stop_rate", "Attacks stopped (any event, attack matrix)", "rate"),
    ("fraud_value_unstopped_brl", "Fraud value not stopped (BRL)", "number"),
    ("fraud_intercept_rate", "Fraud events challenged or blocked (any step-up)", "rate"),
    ("attack_intercept_rate", "Attacks challenged or blocked (any event)", "rate"),
    ("fraud_value_allowed_brl", "Fraud value allowed (BRL)", "number"),
    ("legit_friction_rate", "Legit events with friction", "rate"),
    ("legit_mean_friction", "Legit mean friction (0-5)", "number"),
    ("legit_denied", "Legit events denied", "number"),
    ("legit_review", "Legit events sent to review", "number"),
    ("pix_limit_reviews", "Pix held by the new-account limit", "number"),
    ("legit_pix_limit_reviews", "Legit Pix held by the new-account limit", "number"),
    ("reviews_swapped_for_face", "Reviews swapped for face (bureau-checked face)", "number"),
    ("legit_reviews_swapped_for_face", "Legit reviews swapped for face", "number"),
    ("face_not_enrolled_reviews", "Reviews for no enrolled face", "number"),
    ("legit_face_not_enrolled_reviews", "Legit reviews for no enrolled face", "number"),
    ("bureau_selfies", "Bureau selfies (no enrolled face)", "number"),
    ("legit_bureau_selfies", "Legit bureau selfies", "number"),
    ("bureau_selfie_failures", "Bureau selfies failed (to manual review)", "number"),
    ("otp_suspensions", "OTP suspensions (failed face on profile change)", "number"),
    ("legit_otp_suspended_events", "Legit events moved off OTP by a suspension", "number"),
    ("cost_per_1k_events_brl", "Estimated cost per 1k events (BRL)", "number"),
)


def _cell(value: object, kind: str, base: object = None, *, compare: bool = False) -> str:
    if value is None:
        return "-"
    text = f"{float(str(value)):.2%}" if kind == "rate" else str(value)
    if not compare or base is None:
        return text
    diff = Decimal(str(value)) - Decimal(str(base))
    if diff == 0:
        return f"{text} (=)"
    sign = "+" if diff > 0 else ""
    if kind == "rate":
        return f"{text} ({sign}{diff * 100:.2f} pp)"
    return f"{text} ({sign}{diff.normalize():f})"


def _table(
    reports: list[CandidateReport], pick: Callable[[CandidateReport], Metrics | None]
) -> list[str]:
    lines = [
        "| Metric | " + " | ".join(r.name for r in reports) + " |",
        "|---|" + "---|" * len(reports),
    ]
    data = [pick(r) for r in reports]
    for key, label, kind in _ROWS:
        values = [getattr(m, key) if m else None for m in data]
        cells = [_cell(values[0], kind)]
        cells += [_cell(v, kind, values[0], compare=True) for v in values[1:]]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return lines


def _segment(attr: str, key: str) -> Callable[[CandidateReport], Metrics | None]:
    def pick(report: CandidateReport) -> Metrics | None:
        segments: dict[str, Metrics] = getattr(report, attr)
        return segments.get(key)

    return pick


def render_markdown(report: BacktestReport) -> str:
    """Human-readable comparison; the first candidate is the baseline for the deltas."""
    reports = report.candidates
    base = reports[0].overall
    lines = [
        "# Backtest (SYNTHETIC data)",
        "",
        f"- Window (UTC): {report.start.isoformat()} .. {report.end.isoformat()}",
        f"- Events: {report.events} ({base.fraud_events} fraud in {base.attacks} attacks)",
        f"- Features: {report.feature_set_version}, recomputed every {report.refresh_hours} h",
        f"- Prices: {report.price_version} (same instant for every candidate)",
        f"- Attack matrix: {report.attack_matrix_version or 'none'} (a step-up stops a fraud "
        "only with a factor that resists the attack)",
        "- Face bureau at onboarding (ADR-0031): "
        + (
            f"accounts opened since {report.face_bureau_since.date().isoformat()} have a "
            "bureau-checked face"
            if report.face_bureau_since
            else "not live (no bureau-checked face)"
        ),
        f"- Baseline for deltas: {reports[0].name}",
        "",
        "## Overall",
        "",
        *_table(reports, lambda r: r.overall),
    ]
    for title, attr in (
        ("By use case", "by_use_case"),
        ("By scenario", "by_scenario"),
        ("By account age", "by_account_age"),
    ):
        seen = {k for r in reports for k in getattr(r, attr)}
        keys = [k for k in AGE_SEGMENTS if k in seen] if attr == "by_account_age" else sorted(seen)
        for key in keys:
            lines += ["", f"## {title}: {key}", ""]
            lines += _table(reports, _segment(attr, key))
    lines += ["", "## Factors asked when a fraud was stepped up", ""]
    lines += [f"- {r.name}: {r.overall.fraud_step_up_factors}" for r in reports]
    lines += ["", "## Factors asked of legitimate users", ""]
    lines += [f"- {r.name}: {r.overall.legit_step_up_factors}" for r in reports]
    return "\n".join(lines) + "\n"
