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
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from pydantic import JsonValue

from orchestrator.application.budgets import budgets_for
from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.application.enrichment import Enricher
from orchestrator.application.idempotency import IdempotentResult, run_idempotent
from orchestrator.domain.challenge import DEFAULT_TTL, Challenge
from orchestrator.domain.consumer import Consumer, ConsumerPolicyOverride, validate_context
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import FactorType, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.factors import (
    FACTOR_CATALOG_V1,
    FactorChoice,
    FactorSpec,
)
from orchestrator.domain.finalize import finalize
from orchestrator.domain.otp_suspension import (
    OTP_SUSPENDED,
    is_suspended,
    manual_review_without_face,
)
from orchestrator.domain.pix_limit import (
    COUNTED_OUTCOMES,
    applies,
    hold_for_review,
    limit_reason,
)
from orchestrator.domain.policy import PolicyResult, evaluate
from orchestrator.domain.policy_lifecycle import PolicySet
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.scoring import RULES_V1, ScoringRules, score
from orchestrator.domain.scoring_v2 import RULES_V3, FeatureView, ScoringRulesV2, score_v2
from orchestrator.domain.signals import Signals
from orchestrator.domain.sim_check import OTP_FACTORS, sim_check_exclusions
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
    #: Scorer in shadow (v3 since ADR-0023; ADR-0016): off when no feature store is configured.
    feature_store: FeatureStore | None = None
    shadow_scoring_rules: ScoringRulesV2 = RULES_V3
    feature_timeout_ms: int = 20
    #: OTP suspension log (ADR-0027); ``None``: no subject is ever suspended.
    suspensions: OtpSuspensionStore | None = None
    #: Rolling Pix volume per subject (ADR-0028); ``None``: a new account's window is unknown.
    pix_volume: PixVolumeStore | None = None
    pix_volume_timeout_ms: int = 20

    async def decide(self, event: AuthEvent) -> IdempotentResult:
        """Decide on an event. Raises ``ConsumerRejectedError`` / ``IdempotencyConflictError``."""
        consumer = validate_context(
            event.context, await self.consumers.get(event.context.consumer_id)
        )
        return await run_idempotent(
            self.idempotency,
            scope=event.context.consumer_id,
            key=event.idempotency_key,
            request=event.model_dump(mode="json"),
            operation=lambda: self._decide(event, consumer),
        )

    async def _decide(self, event: AuthEvent, consumer: Consumer) -> dict[str, JsonValue]:
        started = time.perf_counter()
        store = self.feature_store
        features = asyncio.create_task(self._features(store, event)) if store is not None else None
        try:
            enrichment = await self.enricher.enrich(event)
        except BaseException:
            if features is not None:
                features.cancel()
            raise
        assessment = score(event, enrichment.signals, self.scoring_rules)
        policies = self.policies.current()
        override = consumer.override_for(event.context.use_case)
        policy_result = evaluate(event, assessment, policies.active, override=override)
        shadow = _shadow(event, assessment, policies, override, policy_result)
        shadow_score = (
            _shadow_score(
                event,
                enrichment.signals,
                await features,
                self.shadow_scoring_rules,
                policies,
                override,
                policy_result,
            )
            if features is not None
            else None
        )
        now = self.clock()
        decision, choice = self._finalize(event, assessment, policy_result, now)
        decision, choice, pix_limit = await self._pix_limit(
            event, enrichment.signals, policies, decision, choice, now
        )
        cost_events = enrichment.cost_events
        excluded: frozenset[FactorType] = frozenset()
        reasons: tuple[str, ...] = ()
        otp_suspended: bool | None = None
        if self.suspensions is not None and decision.selected_factor in OTP_FACTORS:
            otp_suspended = is_suspended(await self.suspensions.otp_suspensions(event.subject_id))
            if otp_suspended:
                excluded, reasons = OTP_FACTORS, (OTP_SUSPENDED,)
                decision, choice = self._finalize(
                    event, assessment, policy_result, now, excluded, reasons
                )
        sim_check: dict[str, JsonValue] | None = None
        rule = policies.active.sim_check
        if rule is not None and decision.selected_factor in OTP_FACTORS:
            check = await self.enricher.sim_check(event)
            cost_events = (*cost_events, *check.cost_events)
            excl, reason = sim_check_exclusions(rule, check.signal)
            sim_check = {
                "provider": check.outcome.provider,
                "status": check.outcome.status.value,
                "latency_ms": check.outcome.latency_ms,
                "days_since_change": check.signal.days_since_change if check.signal else None,
                "max_days": rule.max_days,
                "excluded_factors": [f.value for f in sorted(excl)],
            }
            if reason is not None:
                decision, choice = self._finalize(
                    event, assessment, policy_result, now, excluded | excl, (*reasons, reason)
                )
        face_enrollment: dict[str, JsonValue] | None = None
        enrollment_rule = policies.active.face_enrollment
        if (
            enrollment_rule is not None
            and decision.selected_factor is FactorType.FACE_BIOMETRICS
            and event.context.use_case in enrollment_rule.manual_review_without_face
        ):
            lookup = await self.enricher.face_enrollment(event)
            face_enrollment = {
                "provider": lookup.outcome.provider,
                "status": lookup.outcome.status.value,
                "latency_ms": lookup.outcome.latency_ms,
                "enrolled": lookup.enrolled,
            }
            # No answer keeps the face challenge: it still has to be passed (never fails open).
            if lookup.enrolled is False:
                decision, choice = manual_review_without_face(decision), None
        enrichment_cost = sum((c.cost_brl for c in cost_events), Decimal(0)).quantize(
            Decimal("0.0001")
        )

        # Estimate only: the factor is billed as a cost_event when the challenge happens
        # (Phase 2), never here, so the ledger holds real charges only.
        factor_estimate = choice.expected_cost_brl if choice else Decimal("0.0000")
        total_estimate = (enrichment_cost + factor_estimate).quantize(Decimal("0.0001"))
        challenge = self._challenge(event, decision, now)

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
                "sim_check": sim_check,
                "otp_suspended": otp_suspended,
                "face_enrollment": face_enrollment,
                "pix_limit": pix_limit,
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
                "consumer_version": consumer.version,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            },
            timestamp=now,
            challenge=challenge,
            budgets=await budgets_for(self.consumers, cost_events),
        )
        await self._count_pix(event, decision, now)
        return response

    async def _pix_limit(
        self,
        event: AuthEvent,
        signals: Signals,
        policies: PolicySet,
        decision: Decision,
        choice: FactorChoice | None,
        now: datetime,
    ) -> tuple[Decision, FactorChoice | None, dict[str, JsonValue] | None]:
        """Hold a new account's Pix over its rolling limit (ADR-0028), with its audit section."""
        rule = policies.active.new_account_pix_limit
        age = signals.bureau.account_age_days if signals.bureau else None
        if rule is None or event.value_brl is None or not applies(rule, event, age):
            return decision, choice, None
        total: Decimal | None = None
        if self.pix_volume is not None:
            try:
                async with asyncio.timeout(self.pix_volume_timeout_ms / 1000):
                    total = await self.pix_volume.total(
                        event.subject_id, now - timedelta(hours=rule.window_hours), now
                    )
            except Exception:
                logger.warning("pix volume unavailable; a new account's Pix goes to review")
        reason = limit_reason(rule, event.value_brl, total)
        audit: dict[str, JsonValue] = {
            "account_age_days": age,
            "window_hours": rule.window_hours,
            "window_total_brl": str(total) if total is not None else None,
            "limit_brl": str(rule.limit_brl),
            "reason": reason,
        }
        if reason is None:
            return decision, choice, audit
        held = hold_for_review(decision, reason)
        return held, (None if held is not decision else choice), audit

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

    def _unit_costs(self, at: datetime) -> dict[FactorType, Decimal]:
        return {
            spec.factor: self.prices.price_for(spec.factor, spec.provider, at).unit_cost_brl
            for spec in self.factor_catalog
        }


def _shadow(
    event: AuthEvent,
    assessment: RiskAssessment,
    policies: PolicySet,
    override: ConsumerPolicyOverride | None,
    active: PolicyResult,
) -> dict[str, JsonValue] | None:
    """Evaluate the shadow policy for the audit trail; never raises."""
    if policies.shadow is None:
        return None
    version = policies.shadow.version
    try:
        result = evaluate(event, assessment, policies.shadow, override=override)
    except Exception as exc:
        logger.exception("shadow policy %s failed; the decision is unaffected", version)
        return {"policy_version": version, "error": type(exc).__name__}
    return {
        "policy_version": version,
        "outcome": result.outcome.value,
        "required_assurance": result.required_assurance.name.lower(),
        "reason_codes": list(result.reason_codes),
        "diverges": (result.outcome, result.required_assurance)
        != (active.outcome, active.required_assurance),
    }


def _shadow_score(
    event: AuthEvent,
    signals: Signals,
    features: FeatureView,
    rules: ScoringRulesV2,
    policies: PolicySet,
    override: ConsumerPolicyOverride | None,
    active: PolicyResult,
) -> dict[str, JsonValue]:
    """Score v2 and evaluate the active policy with it, for the audit trail; never raises."""
    try:
        assessment = score_v2(event, signals, features, rules)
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
    }
