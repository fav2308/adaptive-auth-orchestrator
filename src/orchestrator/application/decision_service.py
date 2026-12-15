"""Decision use case: the deterministic critical path (ADR-0002).

validate consumer -> idempotency -> enrich -> score -> policy -> factor selection
-> append cost events + audit entry -> response.
"""

import time
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import JsonValue

from orchestrator.application.clock import Clock, IdFactory, new_id, utc_now
from orchestrator.application.enrichment import Enricher
from orchestrator.application.idempotency import IdempotentResult, run_idempotent
from orchestrator.domain.consumer import validate_context
from orchestrator.domain.decision import Decision
from orchestrator.domain.enums import AssuranceLevel, FactorType, Outcome, UseCase
from orchestrator.domain.events import AuthEvent
from orchestrator.domain.factors import (
    FACTOR_CATALOG_V1,
    FactorChoice,
    FactorSpec,
    NoEligibleFactorError,
    select_factor,
)
from orchestrator.domain.policy import POLICY_V1, Policy, PolicyResult, evaluate
from orchestrator.domain.risk import RiskAssessment
from orchestrator.domain.scoring import RULES_V1, ScoringRules, score
from orchestrator.ports.audit_log import AuditLog
from orchestrator.ports.consumer_registry import ConsumerRegistry
from orchestrator.ports.cost_ledger import CostLedger
from orchestrator.ports.idempotency import IdempotencyStore
from orchestrator.ports.price_catalog import PriceCatalog

#: Fail-safe when no factor can satisfy a step-up: never allow (CLAUDE.md rule 7).
NO_FACTOR_FALLBACK: dict[UseCase, Outcome] = {
    UseCase.LOGIN: Outcome.DENY,
    UseCase.PIX: Outcome.DENY,
    UseCase.CREDIT_REQUEST: Outcome.MANUAL_REVIEW,
    UseCase.PROFILE_CHANGE: Outcome.DENY,
}


@dataclass
class DecisionService:
    consumers: ConsumerRegistry
    enricher: Enricher
    prices: PriceCatalog
    audit: AuditLog
    costs: CostLedger
    idempotency: IdempotencyStore
    policy: Policy = POLICY_V1
    scoring_rules: ScoringRules = RULES_V1
    factor_catalog: tuple[FactorSpec, ...] = field(default=FACTOR_CATALOG_V1)
    clock: Clock = utc_now
    id_factory: IdFactory = new_id

    async def decide(self, event: AuthEvent) -> IdempotentResult:
        """Decide on an event. Raises ``ConsumerRejectedError`` / ``IdempotencyConflictError``."""
        consumer = await self.consumers.get(event.context.consumer_id)
        validate_context(event.context, consumer)
        return await run_idempotent(
            self.idempotency,
            scope=event.context.consumer_id,
            key=event.idempotency_key,
            request=event.model_dump(mode="json"),
            operation=lambda: self._decide(event),
        )

    async def _decide(self, event: AuthEvent) -> dict[str, JsonValue]:
        started = time.perf_counter()
        enrichment = await self.enricher.enrich(event)
        assessment = score(event, enrichment.signals, self.scoring_rules)
        policy_result = evaluate(event, assessment, self.policy)
        decision, choice = self._finalize(event, assessment, policy_result)
        enrichment_cost = sum((c.cost_brl for c in enrichment.cost_events), Decimal(0)).quantize(
            Decimal("0.0001")
        )

        # Estimate only: the factor is billed as a cost_event when the challenge happens
        # (Phase 2), never here, so the ledger holds real charges only.
        factor_estimate = choice.expected_cost_brl if choice else Decimal("0.0000")
        total_estimate = (enrichment_cost + factor_estimate).quantize(Decimal("0.0001"))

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
        }

        await self.costs.append(enrichment.cost_events)
        await self.audit.append(
            audit_id=self.id_factory(),
            type="decision",
            event_id=event.event_id,
            payload={
                "event": event.model_dump(mode="json"),
                "assessment": assessment.model_dump(mode="json"),
                "policy_result": policy_result.model_dump(mode="json"),
                "decision": decision.model_dump(mode="json"),
                "factor_choice": choice.model_dump(mode="json") if choice else None,
                "cost_estimate": {
                    "enrichment_cost_brl": str(enrichment_cost),
                    "estimated_factor_cost_brl": str(factor_estimate),
                    "estimated_total_cost_brl": str(total_estimate),
                    "factor_estimate_basis": "unit_cost / expected_success_rate",
                },
                "cost_event_ids": [str(c.cost_event_id) for c in enrichment.cost_events],
                "latency_ms": int((time.perf_counter() - started) * 1000),
            },
            timestamp=self.clock(),
        )
        return response

    def _finalize(
        self, event: AuthEvent, assessment: RiskAssessment, result: PolicyResult
    ) -> tuple[Decision, FactorChoice | None]:
        reasons = (*assessment.reason_codes, *result.reason_codes)
        outcome = result.outcome
        required = result.required_assurance
        factor: FactorType | None = None
        choice: FactorChoice | None = None

        if outcome is Outcome.STEP_UP:
            try:
                choice = select_factor(required, self.factor_catalog, self._unit_costs())
                factor = choice.spec.factor
            except NoEligibleFactorError:
                outcome = NO_FACTOR_FALLBACK[event.context.use_case]
                required = AssuranceLevel.NONE
                reasons = (*reasons, "NO_ELIGIBLE_FACTOR")

        decision = Decision(
            event_id=event.event_id,
            outcome=outcome,
            required_assurance=required,
            selected_factor=factor,
            policy_version=result.policy_version,
            reason_codes=reasons,
        )
        return decision, choice

    def _unit_costs(self) -> dict[FactorType, Decimal]:
        return {
            spec.factor: self.prices.price_for(spec.factor, spec.provider).unit_cost_brl
            for spec in self.factor_catalog
        }
