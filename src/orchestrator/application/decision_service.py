"""Decision use case: the deterministic critical path (ADR-0002).

validate consumer -> idempotency -> enrich -> score -> policy -> factor selection
-> append cost events + audit entry -> response.

The active policy decides. A shadow policy, if one is set, is evaluated on the same inputs and
its result is written to the audit entry only: it never changes the response, the cost
ledger or the challenge, and an error in it never fails the decision.

When the chosen factor is an OTP, two checks may rule OTP out and choose the factor again:
the subject's OTP is suspended after a failed face on a profile change (ADR-0027), or, when the
active policy asks for it (ADR-0026), the carrier reports a recent SIM change or does not answer
(that call is billed to the consumer like any enrichment). When the chosen factor is face on a
use case the policy names (ADR-0027), a subject without an enrolled face goes to manual review.

Before those checks, a Pix from a new account that would take its rolling Pix total over the
active policy's limit is put on hold for manual review (ADR-0028). Pix that are allowed or
stepped up are counted after the decision is recorded.

Scorer v2 (ADR-0016) runs the same way when a feature store is configured: features are read
concurrently with enrichment under a short timeout, v2 is scored and evaluated against the
active policy, and the result goes to the audit entry only (``shadow_score``).

Scorer v4 (ADR-0052 §4) is that shadow scorer since 5.2b. Alongside the features it reads, under
``baseline_timeout_ms``, the customer's typing cadence baseline and their Pix count in the last
hour; a store that fails or is too slow is unknown (``BEHAVIOR_BASELINE_UNAVAILABLE``), never
safe, and the decision proceeds as without it. After the decision is recorded, a measured
(``source=device``) typing sample feeds the baseline: at once for an ``allow``, and held until
the challenge passes for a ``step_up`` (``ChallengeService`` releases it). A deny, a review or a
demo scenario event never feeds it.
"""

import asyncio
import logging
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import JsonValue

from orchestrator.application.budgets import budgets_for
from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.application.enrichment import Enricher, FaceEnrollmentResult, SimCheckResult
from orchestrator.application.idempotency import IdempotentResult, run_idempotent
from orchestrator.domain.app_rules import PIX_VELOCITY_WINDOW_HOURS, AppView
from orchestrator.domain.app_signals import TypedField, audit_marker, check_freshness
from orchestrator.domain.behavior_baseline import BaselineWrite, CadenceView, baseline_write
from orchestrator.domain.challenge import DEFAULT_TTL, Challenge
from orchestrator.domain.consumer import Consumer, ConsumerPolicyOverride, validate_context
from orchestrator.domain.cost import CostEvent
from orchestrator.domain.decision import Decision
from orchestrator.domain.demo_directives import (
    DemoDirective,
    check_scenario_allowed,
    directive_for,
)
from orchestrator.domain.enums import FactorType, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.face_instead_of_review import (
    NOT_FACE,
    eligible,
    face_instead_of_review,
    swaps,
)
from orchestrator.domain.face_onboarding import (
    flag,
    inconsistent,
    is_new_account,
    review_new_account_without_face,
)
from orchestrator.domain.factor_results import bureau_checked_iso
from orchestrator.domain.factors import (
    FACTOR_CATALOG_V1,
    FactorChoice,
    FactorSpec,
    priced_choice,
)
from orchestrator.domain.finalize import finalize
from orchestrator.domain.otp_suspension import (
    OTP_SUSPENDED,
    bureau_selfie_without_face,
    is_suspended,
    manual_review_without_face,
)
from orchestrator.domain.pix_limit import (
    COUNTED_OUTCOMES,
    applies,
    hold_for_review,
    limit_reason,
)
from orchestrator.domain.pix_review import PixReviewDeadline, needs_deadline, review_deadline
from orchestrator.domain.policy import Policy, PolicyResult, evaluate
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.pricing import UnknownPriceError
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.scoring import RULES_V1, ScoringRules, score
from orchestrator.domain.scoring_v2 import RULES_V4, FeatureView, ScoringRulesV2, score_with_app
from orchestrator.domain.signals import Signals
from orchestrator.domain.sim_check import OTP_FACTORS, sim_check_exclusions
from orchestrator.ports.behavior_baseline import BehaviorBaselineStore
from orchestrator.ports.challenge_store import OtpSuspensionStore
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.decision_journal import DecisionJournal
from orchestrator.ports.features import FeatureStore
from orchestrator.ports.idempotency import IdempotencyStore
from orchestrator.ports.pix_volume import PixVolumeStore
from orchestrator.ports.policy_registry import PolicyRegistry
from orchestrator.ports.price_catalog import PriceCatalog

logger = logging.getLogger(__name__)


@dataclass
class DecisionService:
    consumers: ConsumerRegistry
    enricher: Enricher
    prices: PriceCatalog
    journal: DecisionJournal
    idempotency: IdempotencyStore
    policies: PolicyRegistry
    scoring_rules: ScoringRules = RULES_V1
    factor_catalog: tuple[FactorSpec, ...] = field(default=FACTOR_CATALOG_V1)
    challenge_ttl: timedelta = DEFAULT_TTL
    clock: Clock = utc_now
    id_factory: IdFactory = new_id
    #: Scorer in shadow (v4 since ADR-0052, v3 before; ADR-0016): off when no feature store
    #: is configured.
    feature_store: FeatureStore | None = None
    shadow_scoring_rules: ScoringRulesV2 = RULES_V4
    feature_timeout_ms: int = 20
    #: Typing cadence baseline of scorer v4 (ADR-0052 §4); ``None``: v4 sees it unavailable,
    #: and nothing is written. The baseline and the Pix count of v4 are read under
    #: ``baseline_timeout_ms``, alongside enrichment.
    baseline: BehaviorBaselineStore | None = None
    baseline_timeout_ms: int = 20
    #: Demo scenarios (ADR-0052 §3): a ``source=scenario`` event is accepted only with these
    #: on, outside production, from a ``demo`` consumer (422 otherwise).
    demo_scenarios: bool = False
    environment: str = "local"
    #: OTP suspension log (ADR-0027); ``None``: no subject is ever suspended.
    suspensions: OtpSuspensionStore | None = None
    #: Rolling Pix volume per subject (ADR-0028); ``None``: a new account's window is unknown.
    pix_volume: PixVolumeStore | None = None
    pix_volume_timeout_ms: int = 20
    #: The shadow policy's whole path (ADR-0029), after the active one; on timeout the
    #: audit gets an error and the decision is unaffected.
    shadow_timeout_ms: int = 50
    #: The bureau selfie offered to a customer without a face (ADR-0031); ``None``: no face
    #: bureau is configured, so such a customer goes to manual review.
    bureau_selfie: FactorSpec | None = None
    #: Since when onboarding enrolls a bureau-checked face (ADR-0032); ``None``: no check.
    face_onboarding_since: datetime | None = None
    #: Deadline of a Pix held for manual review (ADR-0034); ``None``: no deadline.
    pix_review_deadline: PixReviewDeadline | None = None
    #: Background writes in flight (the baseline sample): kept so they are not collected.
    _background: set["asyncio.Task[None]"] = field(default_factory=set, init=False, repr=False)

    async def decide(self, event: AuthEvent) -> IdempotentResult:
        """Decide on an event. Raises ``ConsumerRejectedError`` / ``IdempotencyConflictError``."""
        consumer = validate_context(
            event.context, await self.consumers.get(event.context.consumer_id)
        )
        return await run_idempotent(
            self.idempotency,
            scope=event.context.consumer_id,
            key=event.idempotency_key,
            request=_fingerprinted(event),
            operation=lambda: self._decide(event, consumer),
        )

    async def _decide(self, event: AuthEvent, consumer: Consumer) -> dict[str, JsonValue]:
        if event.app_signals is not None:
            # Inside the idempotent run: a retry of a recorded decision replays it, however
            # old its signals are now; a new request with stale signals is refused before
            # anything is called, billed or written (ADR-0052 §2).
            check_freshness(event.app_signals, event.timestamp, self.clock())
            check_scenario_allowed(
                event.app_signals,
                consumer,
                enabled=self.demo_scenarios,
                environment=self.environment,
            )
        # Guarded like scenario acceptance (ADR-0052 §3): ``None`` unless allowed here.
        directive = directive_for(
            event.app_signals,
            consumer,
            enabled=self.demo_scenarios,
            environment=self.environment,
        )
        started = time.perf_counter()
        # Per-stage wall time for the decision trace (ADR-0045); measured, never decided on.
        clock = _StageClock(started)
        store = self.feature_store
        features = asyncio.create_task(self._features(store, event)) if store is not None else None
        app_reads = (
            asyncio.create_task(self._app_view(event))
            if store is not None and self.shadow_scoring_rules.app is not None
            else None
        )
        try:
            enrichment = await self.enricher.enrich(event, directive)
        except BaseException:
            for task in (features, app_reads):
                if task is not None:
                    task.cancel()
            raise
        clock.lap("enrichment")
        assessment = score(event, enrichment.signals, self.scoring_rules)
        clock.lap("scoring")
        policies = self.policies.current()
        override = consumer.override_for(event.context.use_case)
        policy_result = evaluate(event, assessment, policies.active, override=override)
        clock.lap("policy")
        shadow_score = (
            _shadow_score(
                event,
                enrichment.signals,
                await features,
                await app_reads if app_reads is not None else None,
                self.shadow_scoring_rules,
                policies,
                override,
                policy_result,
            )
            if features is not None
            else None
        )
        now = self.clock()
        lookups = _Lookups(self, event, now, directive)
        active = await self._apply(
            event,
            assessment,
            policy_result,
            policies.active,
            enrichment.signals,
            lookups,
            live=True,
        )
        clock.lap("rules")
        decision, choice = active.decision, active.choice
        cost_events = (*enrichment.cost_events, *active.cost_events)
        shadow = await self._shadow(
            event, assessment, policies, override, enrichment.signals, lookups, decision
        )
        clock.lap("shadow")
        enrichment_cost = sum((c.cost_brl for c in cost_events), Decimal(0)).quantize(
            Decimal("0.0001")
        )

        # Estimate only: the factor is billed as a cost_event when the challenge happens
        # (Phase 2), never here, so the ledger holds real charges only.
        factor_estimate = choice.expected_cost_brl if choice else Decimal("0.0000")
        total_estimate = (enrichment_cost + factor_estimate).quantize(Decimal("0.0001"))
        challenge = self._challenge(event, decision, now)
        rule = self.pix_review_deadline
        deadline = (
            review_deadline(rule, now).isoformat()
            if rule is not None and needs_deadline(event.context.use_case, decision)
            else None
        )

        response: dict[str, JsonValue] = {
            "event_id": str(event.event_id),
            "outcome": decision.outcome.value,
            "required_assurance": decision.required_assurance.name.lower(),
            "selected_factor": decision.selected_factor.value if decision.selected_factor else None,
            "reason_codes": list(decision.reason_codes),
            "score": assessment.score,
            "confidence": assessment.confidence,
            "degraded": enrichment.signals.degraded,
            "policy_version": decision.policy_version,
            "scorer_version": assessment.scorer_version,
            "enrichment_cost_brl": str(enrichment_cost),
            "estimated_factor_cost_brl": str(factor_estimate),
            "estimated_total_cost_brl": str(total_estimate),
            "challenge_id": str(challenge.challenge_id) if challenge else None,
            "challenge_expires_at": challenge.expires_at.isoformat() if challenge else None,
            "review_deadline": deadline,
        }

        await self.journal.record(
            cost_events=cost_events,
            audit_id=self.id_factory(),
            audit_type="decision",
            event_id=event.event_id,
            payload={
                "event": event.model_dump(mode="json"),
                "assessment": assessment.model_dump(mode="json"),
                "policy_result": policy_result.model_dump(mode="json"),
                "shadow": shadow,
                "shadow_score": shadow_score,
                **active.sections,
                "decision": decision.model_dump(mode="json"),
                "factor_choice": choice.model_dump(mode="json") if choice else None,
                "cost_estimate": {
                    "enrichment_cost_brl": str(enrichment_cost),
                    "estimated_factor_cost_brl": str(factor_estimate),
                    "estimated_total_cost_brl": str(total_estimate),
                    "factor_estimate_basis": "unit_cost / expected_success_rate",
                },
                "cost_event_ids": [str(c.cost_event_id) for c in cost_events],
                "challenge_id": str(challenge.challenge_id) if challenge else None,
                "review_deadline": deadline,
                "consumer_version": consumer.version,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "timings_ms": clock.laps,
                **_app_signals_section(event),
                **_directive_section(directive),
            },
            timestamp=now,
            challenge=challenge,
            budgets=await budgets_for(self.consumers, cost_events),
        )
        await self._count_pix(event, decision, now)
        await self._in_background(self._feed_baseline(event, decision, challenge, now))
        return response

    async def _apply(
        self,
        event: AuthEvent,
        assessment: RiskAssessment,
        result: PolicyResult,
        policy: Policy,
        signals: Signals,
        lookups: "_Lookups",
        *,
        live: bool,
    ) -> "_Applied":
        """Finalize ``result`` and apply ``policy``'s rules: the same path for the active
        policy (``live``) and the shadow one, which pays for nothing (ADR-0029).

        Order: face instead of a score-band review (ADR-0031), new-account Pix limit
        (ADR-0028), OTP suspension and SIM check before an OTP (ADR-0027, ADR-0026), face
        enrollment before a face (ADR-0027).
        """
        now = lookups.now
        decision, choice = self._finalize(event, assessment, result, now)
        sections: dict[str, JsonValue] = {
            "face_onboarding": None,
            "pix_limit": None,
            "otp_suspended": None,
            "sim_check": None,
            "face_enrollment": None,
        }
        costs: tuple[CostEvent, ...] = ()

        age = signals.bureau.account_age_days if signals.bureau else None
        new_account = is_new_account(age, now, self.face_onboarding_since)
        swap = policy.face_instead_of_review
        if eligible(swap, event.context.use_case, result, assessment.reason_codes):
            lookup = await lookups.face_enrollment()
            sections["face_enrollment"] = _face_section(lookup)
            sections["face_onboarding"] = self._onboarding_section(lookup, new_account)
            swapped = swaps(lookup.enrollment)
            sections["face_instead_of_review"] = {"applied": swapped}
            if swapped:
                result = face_instead_of_review(result)
                decision, choice = self._finalize(event, assessment, result, now, NOT_FACE)
            elif inconsistent(lookup.enrollment, new_account=new_account):
                decision = flag(decision)

        limit = policy.new_account_pix_limit
        if limit is not None and event.value_brl is not None and applies(limit, event, age):
            total = await lookups.pix_total(limit.window_hours)
            reason = limit_reason(limit, event.value_brl, total)
            sections["pix_limit"] = {
                "account_age_days": age,
                "window_hours": limit.window_hours,
                "window_total_brl": str(total) if total is not None else None,
                "limit_brl": str(limit.limit_brl),
                "reason": reason,
            }
            if reason is not None:
                held = hold_for_review(decision, reason)
                if held is not decision:
                    decision, choice = held, None

        excluded: frozenset[FactorType] = frozenset()
        reasons: tuple[str, ...] = ()
        if self.suspensions is not None and decision.selected_factor in OTP_FACTORS:
            suspended = await lookups.otp_suspended()
            sections["otp_suspended"] = suspended
            if suspended:
                excluded, reasons = OTP_FACTORS, (OTP_SUSPENDED,)
                decision, choice = self._finalize(event, assessment, result, now, excluded, reasons)

        rule = policy.sim_check
        if rule is not None and decision.selected_factor in OTP_FACTORS:
            check = await lookups.sim_check(live=live)
            if check is None:
                # Shadow only, and the active decision did not ask the carrier: it is not
                # paid for the shadow, so the SIM is assumed unchanged (ADR-0029).
                sections["sim_check"] = {"status": SKIPPED_IN_SHADOW, "max_days": rule.max_days}
            else:
                if live:
                    costs = check.cost_events
                excl, reason = sim_check_exclusions(rule, check.signal)
                sections["sim_check"] = {
                    "provider": check.outcome.provider,
                    "status": check.outcome.status.value,
                    "latency_ms": check.outcome.latency_ms,
                    "days_since_change": (check.signal.days_since_change if check.signal else None),
                    "max_days": rule.max_days,
                    "excluded_factors": [f.value for f in sorted(excl)],
                }
                if reason is not None:
                    decision, choice = self._finalize(
                        event, assessment, result, now, excluded | excl, (*reasons, reason)
                    )

        enrollment = policy.face_enrollment
        if (
            enrollment is not None
            and decision.selected_factor is FactorType.FACE_BIOMETRICS
            and event.context.use_case in enrollment.manual_review_without_face
        ):
            lookup = await lookups.face_enrollment()
            sections["face_enrollment"] = _face_section(lookup)
            sections["face_onboarding"] = self._onboarding_section(lookup, new_account)
            # No answer keeps the face challenge: it still has to be passed (never fails open).
            if lookup.enrolled is False and new_account:
                # ADR-0032: a new account always has a face; no bureau selfie on a fresh account.
                decision, choice = review_new_account_without_face(decision), None
            elif inconsistent(lookup.enrollment, new_account=new_account):
                decision = flag(decision)
            elif lookup.enrolled is False:
                selfie = self._bureau_selfie(policy, event.context.use_case, now)
                if policy.bureau_selfie is not None:
                    sections["bureau_selfie"] = {"offered": selfie is not None}
                if selfie is None:
                    decision, choice = manual_review_without_face(decision), None
                else:
                    decision, choice = bureau_selfie_without_face(decision), selfie
        return _Applied(decision, choice, costs, sections)

    async def _shadow(
        self,
        event: AuthEvent,
        assessment: RiskAssessment,
        policies: PolicySet,
        override: ConsumerPolicyOverride | None,
        signals: Signals,
        lookups: "_Lookups",
        active: Decision,
    ) -> dict[str, JsonValue] | None:
        """What the shadow policy would decide, for the audit trail only; never raises.

        It runs the whole decision path (ADR-0029) with the lookups the active decision
        already made, under its own timeout, and never opens a challenge, bills or writes.
        """
        if policies.shadow is None:
            return None
        version = policies.shadow.version
        try:
            async with asyncio.timeout(self.shadow_timeout_ms / 1000):
                result = evaluate(event, assessment, policies.shadow, override=override)
                applied = await self._apply(
                    event, assessment, result, policies.shadow, signals, lookups, live=False
                )
        except Exception as exc:
            logger.exception("shadow policy %s failed; the decision is unaffected", version)
            return {"policy_version": version, "error": type(exc).__name__}
        shadow = applied.decision
        divergence: list[JsonValue] = [
            name
            for name, mine, theirs in (
                ("outcome", shadow.outcome, active.outcome),
                ("required_assurance", shadow.required_assurance, active.required_assurance),
                ("selected_factor", shadow.selected_factor, active.selected_factor),
            )
            if mine != theirs
        ]
        return {
            "policy_version": version,
            "outcome": shadow.outcome.value,
            "required_assurance": shadow.required_assurance.name.lower(),
            "selected_factor": shadow.selected_factor.value if shadow.selected_factor else None,
            "reason_codes": list(shadow.reason_codes),
            # Estimate only, like the active one: nothing is billed for the shadow.
            "estimated_factor_cost_brl": str(
                applied.choice.expected_cost_brl if applied.choice else Decimal("0.0000")
            ),
            "diverges": bool(divergence),
            "divergence": divergence,
            **applied.sections,
        }

    async def _count_pix(self, event: AuthEvent, decision: Decision, now: datetime) -> None:
        """Count a Pix that went through or was stepped up; never fails the decision."""
        if (
            self.pix_volume is None
            or event.context.use_case is not UseCase.PIX
            or event.value_brl is None
            or decision.outcome not in COUNTED_OUTCOMES
        ):
            return
        try:
            async with asyncio.timeout(self.pix_volume_timeout_ms / 1000):
                await self.pix_volume.add(event.subject_id, event.event_id, event.value_brl, now)
        except Exception:
            # Recorded already; an uncounted Pix only understates the window (logged for ops).
            logger.exception("could not count Pix %s toward the rolling volume", event.event_id)

    async def _in_background(self, work: Coroutine[Any, Any, None]) -> None:
        """Run ``work`` off the answer's path, under its own timeout (it never raises).

        The task gets one loop turn now: a store that answers without I/O is done before the
        answer, and a real one adds no latency to it (the 300 ms budget is unchanged).
        """
        task = asyncio.ensure_future(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        await asyncio.sleep(0)

    async def settle(self) -> None:
        """Wait for the background writes in flight (tests, graceful shutdown)."""
        if self._background:
            await asyncio.gather(*self._background)

    async def _feed_baseline(
        self, event: AuthEvent, decision: Decision, challenge: Challenge | None, now: datetime
    ) -> None:
        """Feed the typing baseline after the decision is recorded; never fails the decision.

        An ``allow`` adds the sample; a ``step_up`` holds it until its challenge passes.
        """
        store, signals = self.baseline, event.app_signals
        write = baseline_write(signals, decision.outcome)
        if store is None or write is None or signals is None or signals.typing is None:
            return
        typing = signals.typing
        try:
            async with asyncio.timeout(self.baseline_timeout_ms / 1000):
                if write is BaselineWrite.ADD:
                    await store.add(
                        event.subject_id, typing.field, event.event_id, typing.interval_mean_ms, now
                    )
                elif challenge is not None:
                    # Under the challenge's id: another decision of the same event (a new
                    # idempotency key) has its own challenge and its own held sample.
                    await store.hold(
                        challenge.challenge_id,
                        event.subject_id,
                        typing.field,
                        typing.interval_mean_ms,
                        challenge.expires_at,
                        event_id=event.event_id,
                    )
        except Exception:
            # Recorded already; a missing sample only delays the baseline (logged for ops).
            logger.exception("could not feed the behavior baseline for %s", event.event_id)

    def _finalize(
        self,
        event: AuthEvent,
        assessment: RiskAssessment,
        result: PolicyResult,
        now: datetime,
        excluded: frozenset[FactorType] = frozenset(),
        reasons: tuple[str, ...] = (),
    ) -> tuple[Decision, FactorChoice | None]:
        return finalize(
            event,
            assessment,
            result,
            self.factor_catalog,
            self._unit_costs(now),
            excluded=excluded,
            extra_reasons=reasons,
        )

    def _challenge(self, event: AuthEvent, decision: Decision, now: datetime) -> Challenge | None:
        """A ``step_up`` opens a challenge, stored atomically with the decision."""
        if decision.selected_factor is None:
            return None
        return Challenge(
            challenge_id=self.id_factory(),
            event_id=event.event_id,
            context=event.context,
            subject_id=event.subject_id,
            required_assurance=decision.required_assurance,
            initial_factor=decision.selected_factor,
            created_at=now,
            expires_at=now + self.challenge_ttl,
        )

    async def _features(self, store: FeatureStore, event: AuthEvent) -> FeatureView:
        """Features of the event's subject and device; never raises (unknown on failure)."""
        try:
            async with asyncio.timeout(self.feature_timeout_ms / 1000):
                subject, device = await asyncio.gather(
                    store.subject(event.subject_id), store.device(event.device_id)
                )
        except Exception:
            logger.warning("feature store unavailable; scorer v2 sees unknown features")
            return FeatureView.unavailable()
        return FeatureView(available=True, subject=subject, device=device)

    async def _app_view(self, event: AuthEvent) -> AppView:
        """The baseline and the Pix count scorer v4 reads; never raises (unknown on failure)."""
        typing = event.app_signals.typing if event.app_signals is not None else None
        pix = event.context.use_case is UseCase.PIX
        cadence, count = await asyncio.gather(
            self._cadence(event.subject_id, typing.field) if typing is not None else _nothing(),
            self._pix_count(event.subject_id) if pix else _nothing(),
        )
        return AppView(cadence=cadence, pix_count_1h=count)

    async def _cadence(self, subject_id: str, field: TypedField) -> CadenceView:
        store = self.baseline
        if store is None:
            return CadenceView.unavailable()
        try:
            async with asyncio.timeout(self.baseline_timeout_ms / 1000):
                samples = await store.samples(subject_id, field)
        except Exception:
            logger.warning("behavior baseline unavailable; scorer v4 sees it as unknown")
            return CadenceView.unavailable()
        return CadenceView(available=True, samples=samples)

    async def _pix_count(self, subject_id: str) -> int | None:
        store = self.pix_volume
        if store is None:
            return None
        now = self.clock()
        try:
            async with asyncio.timeout(self.baseline_timeout_ms / 1000):
                return await store.count(
                    subject_id, now - timedelta(hours=PIX_VELOCITY_WINDOW_HOURS), now
                )
        except Exception:
            logger.warning("pix volume unavailable; scorer v4 sees no Pix count")
            return None

    def _onboarding_section(self, lookup: FaceEnrollmentResult, new_account: bool) -> JsonValue:
        """The ADR-0032 check of the lookup; ``None`` when no go-live is configured."""
        since = self.face_onboarding_since
        if since is None:
            return None
        return {
            "since": since.isoformat(),
            "new_account": new_account,
            "inconsistent": inconsistent(lookup.enrollment, new_account=new_account),
        }

    def _bureau_selfie(
        self, policy: Policy, use_case: UseCase, now: datetime
    ) -> FactorChoice | None:
        """The priced bureau selfie, when the policy offers it here (ADR-0031, decision C).

        No face bureau, or no price yet (before it joined), keeps the manual review.
        """
        rule, spec = policy.bureau_selfie, self.bureau_selfie
        if rule is None or spec is None or use_case not in rule.use_cases:
            return None
        try:
            price = self.prices.price_for(spec.factor, spec.provider, now)
        except UnknownPriceError:
            return None
        return priced_choice(spec, price.unit_cost_brl)

    def _unit_costs(self, at: datetime) -> dict[FactorType, Decimal]:
        return {
            spec.factor: self.prices.price_for(spec.factor, spec.provider, at).unit_cost_brl
            for spec in self.factor_catalog
        }


def _fingerprinted(event: AuthEvent) -> dict[str, JsonValue]:
    """The event as hashed for idempotency. ``app_signals`` are left out of the event's dump
    (never stored), so they are added here: the same key with other signals is a different
    request. Only a hash of it is kept. Without app signals it is the event's dump as before.
    """
    request: dict[str, JsonValue] = event.model_dump(mode="json")
    if event.app_signals is not None:
        request["app_signals"] = event.app_signals.model_dump(mode="json")
    return request


def _app_signals_section(event: AuthEvent) -> dict[str, JsonValue]:
    """The ``app_signals`` audit section (the marker only), present only when sent."""
    if event.app_signals is None:
        return {}
    return {"app_signals": audit_marker(event.app_signals)}


def _directive_section(directive: DemoDirective | None) -> dict[str, JsonValue]:
    """The ``demo_directive`` audit section, present only when a scenario steered the
    simulators (ADR-0052 §3), so an analyst sees which signals the demo injected."""
    if directive is None:
        return {}
    return {"demo_directive": directive.model_dump(mode="json")}


async def _nothing() -> None:
    return None


def _shadow_score(
    event: AuthEvent,
    signals: Signals,
    features: FeatureView,
    app: AppView | None,
    rules: ScoringRulesV2,
    policies: PolicySet,
    override: ConsumerPolicyOverride | None,
    active: PolicyResult,
) -> dict[str, JsonValue]:
    """Score v2+ and evaluate the active policy with it, for the audit trail; never raises.

    ``app_rules`` (v4) keeps results only: never the cadence means (ADR-0052 §4, §7).
    """
    try:
        assessment, app_result = score_with_app(event, signals, features, rules, app)
        result = evaluate(event, assessment, policies.active, override=override)
    except Exception as exc:
        logger.exception("scorer %s failed; the decision is unaffected", rules.version)
        return {"scorer_version": rules.version, "error": type(exc).__name__}
    return {
        "scorer_version": rules.version,
        "feature_set_version": rules.behavior.feature_set_version,
        "features_available": features.available,
        "subject_features": (
            features.subject.model_dump(mode="json") if features.subject else None
        ),
        "device_features": features.device.model_dump(mode="json") if features.device else None,
        "score": assessment.score,
        "reason_codes": list(assessment.reason_codes),
        "policy_version": result.policy_version,
        "outcome": result.outcome.value,
        "required_assurance": result.required_assurance.name.lower(),
        "diverges": (result.outcome, result.required_assurance)
        != (active.outcome, active.required_assurance),
        "app_rules": (
            app_result.section(rules.app)
            if app_result is not None and rules.app is not None
            else None
        ),
    }


#: ``sim_check.status`` of a shadow decision that did not ask the carrier (ADR-0029).
SKIPPED_IN_SHADOW = "skipped_in_shadow"


@dataclass(frozen=True)
class _Applied:
    decision: Decision
    choice: FactorChoice | None
    #: Billable calls made on the way (the SIM check), active decision only.
    cost_events: tuple[CostEvent, ...]
    #: Audit sections: ``pix_limit``, ``otp_suspended``, ``sim_check``, ``face_enrollment``
    #: ``face_onboarding`` (ADR-0032) and, only under a policy with the rule,
    #: ``face_instead_of_review`` and ``bureau_selfie``.
    sections: dict[str, JsonValue]


class _Lookups:
    """Per-event reads shared by the active and the shadow decision (ADR-0029).

    Each answer is read at most once; the shadow reuses what the active decision read. Only a
    live call may ask the carrier (paid): the shadow gets ``None`` when nobody asked.
    """

    def __init__(
        self,
        service: DecisionService,
        event: AuthEvent,
        now: datetime,
        directive: DemoDirective | None = None,
    ) -> None:
        self.service = service
        self.event = event
        self.now = now
        self.directive = directive
        self._pix: dict[int, Decimal | None] = {}
        self._suspended: bool | None = None
        self._sim: SimCheckResult | None = None
        self._face: FaceEnrollmentResult | None = None

    async def pix_total(self, window_hours: int) -> Decimal | None:
        """Rolling Pix total, or ``None`` when the counter does not answer."""
        if window_hours not in self._pix:
            self._pix[window_hours] = await self._read_pix(window_hours)
        return self._pix[window_hours]

    async def _read_pix(self, window_hours: int) -> Decimal | None:
        store = self.service.pix_volume
        if store is None:
            return None
        try:
            async with asyncio.timeout(self.service.pix_volume_timeout_ms / 1000):
                return await store.total(
                    self.event.subject_id, self.now - timedelta(hours=window_hours), self.now
                )
        except Exception:
            logger.warning("pix volume unavailable; a new account's Pix goes to review")
            return None

    async def otp_suspended(self) -> bool:
        if self._suspended is None:
            store = self.service.suspensions
            events = await store.otp_suspensions(self.event.subject_id) if store else ()
            self._suspended = is_suspended(events)
        return self._suspended

    async def sim_check(self, *, live: bool) -> SimCheckResult | None:
        if self._sim is None and live:
            self._sim = await self.service.enricher.sim_check(self.event, self.directive)
        return self._sim

    async def face_enrollment(self) -> FaceEnrollmentResult:
        if self._face is None:
            self._face = await self.service.enricher.face_enrollment(self.event)
        return self._face


class _StageClock:
    """Milliseconds spent in each stage since the previous lap, to three decimals."""

    def __init__(self, started: float) -> None:
        self._last = started
        self.laps: dict[str, JsonValue] = {}

    def lap(self, stage: str) -> None:
        now = time.perf_counter()
        self.laps[stage] = round((now - self._last) * 1000, 3)
        self._last = now


def _face_section(lookup: FaceEnrollmentResult) -> dict[str, JsonValue]:
    """The audit section of the face enrollment lookup (ADR-0027, ADR-0031)."""
    return {
        "provider": lookup.outcome.provider,
        "status": lookup.outcome.status.value,
        "latency_ms": lookup.outcome.latency_ms,
        "enrolled": lookup.enrolled,
        "bureau_checked_at": bureau_checked_iso(lookup.enrollment),
    }
