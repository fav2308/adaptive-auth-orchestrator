"""POST /v1/decisions and the GETs on /v1/decisions/{event_id}: thin HTTP layer.

No business logic here: decisions come from DecisionService, explanations from the
out-of-band explainer agent (ADR-0020), which never changes a decision.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, ValidationError

from orchestrator.agents.explainer import ExplainerDisabledError, ExplanationService
from orchestrator.api.auth import AuthenticatedConsumer, resolve_consumer
from orchestrator.application.decision_service import DecisionService
from orchestrator.application.identity import IdentityService
from orchestrator.application.review_status import (
    ReviewStatusService,
    ReviewStatusUnavailableError,
)
from orchestrator.domain.app_context import map_context
from orchestrator.domain.app_signals import AppSignals
from orchestrator.domain.context import ConsumptionContext
from orchestrator.domain.cpf import parse_cpf
from orchestrator.domain.enums import Channel, UseCase
from orchestrator.domain.events import AuthEvent, CoarseLocation
from orchestrator.domain.primitives import BRL, Identifier

router = APIRouter(prefix="/v1", tags=["decisions"])


class DecisionRequest(BaseModel):
    """Money is sent as a string (e.g. ``"150.00"``): JSON numbers are floats.

    The consumer comes from the API key. ``consumer_id`` is optional and, if sent, must match.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    consumer_id: Identifier | None = None
    cost_center: Identifier
    business_unit: Identifier
    use_case: UseCase
    channel: Channel
    subject_id: Identifier
    device_id: Identifier
    value_brl: BRL | None = None
    timestamp: AwareDatetime
    network_id: Identifier | None = Field(
        default=None,
        description="Pseudonymous fingerprint of the Wi-Fi or carrier network (never an IP).",
    )
    location: CoarseLocation | None = Field(
        default=None, description="Approximate location; rounded to 0.1 degree on receipt."
    )
    customer_document: SecretStr | None = Field(
        default=None,
        description="The customer's CPF (digits or 000.000.000-00), optional (ADR-0051). "
        "Stored sealed (AES-256-GCM) with a blind index, so analysts can find the customer's "
        "cases by CPF; it never enters the decision, the audit trail or the logs.",
    )
    app_signals: AppSignals | None = Field(
        default=None,
        description="Derived device signals of a bank app, `app-signals-v1` (ADR-0052), "
        "optional. `geo.geohash` becomes `location` and `network.wifi_hash` becomes "
        "`network_id` (`wifi:<hash>`): sending either of those as well answers "
        "`422 CONFLICTING_CONTEXT`. Invalid signals answer `422 INVALID_APP_SIGNALS`, "
        "without echoing values. Only `schema_version`, `source` and `scenario` are kept.",
    )

    def to_event(self, idempotency_key: str, consumer_id: str) -> AuthEvent:
        """Raises ``ConflictingContextError`` (domain mapping, ADR-0052)."""
        mapped = map_context(self.app_signals, self.location, self.network_id)
        return AuthEvent(
            event_id=self.event_id,
            idempotency_key=idempotency_key,
            context=ConsumptionContext(
                consumer_id=consumer_id,
                cost_center=self.cost_center,
                business_unit=self.business_unit,
                use_case=self.use_case,
            ),
            channel=self.channel,
            subject_id=self.subject_id,
            device_id=self.device_id,
            value_brl=self.value_brl,
            timestamp=self.timestamp,
            network_id=mapped.network_id,
            location=mapped.location,
            app_signals=mapped.app_signals,
        )


class DecisionResponse(BaseModel):
    event_id: UUID
    outcome: str
    required_assurance: str
    selected_factor: str | None
    reason_codes: list[str]
    score: int
    confidence: float
    degraded: bool
    policy_version: str
    scorer_version: str
    enrichment_cost_brl: str
    estimated_factor_cost_brl: str = Field(
        description="Expected cost of the selected factor (unit cost / success rate). "
        "Not billed here: the factor is billed when the challenge happens."
    )
    estimated_total_cost_brl: str
    challenge_id: UUID | None = Field(
        default=None, description="Set for step_up: send and answer the factor through it."
    )
    challenge_expires_at: str | None = None
    review_deadline: str | None = Field(
        default=None,
        description="Set for a Pix held for manual review (ADR-0034): the verdict is due by "
        "then; with none, the Pix is denied.",
    )


def get_decision_service(request: Request) -> DecisionService:
    service: DecisionService = request.app.state.decision_service
    return service


def get_identity_service(request: Request) -> IdentityService:
    service: IdentityService = request.app.state.identity
    return service


@router.post("/decisions", response_model=DecisionResponse)
async def create_decision(
    body: DecisionRequest,
    response: Response,
    idempotency_key: Annotated[Identifier, Header(alias="Idempotency-Key")],
    service: Annotated[DecisionService, Depends(get_decision_service)],
    identity: Annotated[IdentityService, Depends(get_identity_service)],
    consumer: AuthenticatedConsumer,
) -> DecisionResponse:
    consumer_id = resolve_consumer(consumer, body.consumer_id)
    try:
        event = body.to_event(idempotency_key, consumer_id)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False)) from exc
    cpf = body.customer_document.get_secret_value() if body.customer_document else None
    if cpf is not None:
        parse_cpf(cpf)  # a bad CPF is rejected before anything is decided or written
    result = await service.decide(event)
    if cpf is not None:
        # After the decision: a failure here answers an error and the client retries with the
        # same Idempotency-Key, which replays the decision and stores the link (ADR-0051).
        await identity.link(event.event_id, consumer_id, event.subject_id, cpf)
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return DecisionResponse.model_validate(result.response)


class FactorExplanationResponse(BaseModel):
    reason_code: str
    text: str


class ExplanationResponse(BaseModel):
    event_id: UUID
    decision_audit_id: UUID = Field(description="The recorded decision explained (latest one).")
    audience: str = Field(description="Always `internal`: not for the end customer.")
    summary: str
    factors: list[FactorExplanationResponse]
    next_step: str
    cached: bool = Field(description="Read back from an earlier run: no model call, no cost.")
    run_id: UUID
    generated_at: str
    agent_version: str


def get_explanation_service(request: Request) -> ExplanationService:
    service: ExplanationService | None = getattr(request.app.state, "explanation_service", None)
    if service is None:
        raise ExplainerDisabledError
    return service


@router.get("/decisions/{event_id}/explanation", response_model=ExplanationResponse)
async def explain_decision(
    event_id: UUID,
    service: Annotated[ExplanationService, Depends(get_explanation_service)],
    consumer: AuthenticatedConsumer,
) -> ExplanationResponse:
    """Explain the caller's latest decision for ``event_id`` (internal audience).

    Generated once per decision and explainer version (billed to the caller), then cached.
    Another consumer's event answers 404, as if it did not exist.
    """
    view = await service.explain(consumer, event_id)
    return ExplanationResponse(
        event_id=view.event_id,
        decision_audit_id=view.decision_audit_id,
        audience=view.audience,
        summary=view.explanation.summary,
        factors=[
            FactorExplanationResponse(reason_code=f.reason_code, text=f.text)
            for f in view.explanation.factors
        ],
        next_step=view.explanation.next_step,
        cached=view.cached,
        run_id=view.run_id,
        generated_at=view.generated_at.isoformat(),
        agent_version=view.agent_version,
    )


class ReviewStatusResponse(BaseModel):
    event_id: UUID
    decision_audit_id: UUID = Field(description="The decision sent to review (latest one).")
    status: str = Field(description="`pending`, `released`, `denied` or `expired` (ADR-0034).")
    review_deadline: str | None = Field(
        description="When the verdict is due; `null` for a case with no deadline."
    )
    reason_code: str | None = Field(description="`PIX_REVIEW_EXPIRED` once expired.")
    verdict: str | None = Field(description="The analyst's verdict, if recorded.")
    verdict_at: str | None
    late: bool = Field(description="The verdict came after the deadline: it did not count.")


def get_review_status_service(request: Request) -> ReviewStatusService:
    service: ReviewStatusService | None = getattr(request.app.state, "review_status", None)
    if service is None:
        raise ReviewStatusUnavailableError
    return service


@router.get("/decisions/{event_id}/review", response_model=ReviewStatusResponse)
async def review_status(
    event_id: UUID,
    service: Annotated[ReviewStatusService, Depends(get_review_status_service)],
    consumer: AuthenticatedConsumer,
) -> ReviewStatusResponse:
    """Status of the caller's case held for manual review (ADR-0034, decision E).

    Derived when read. Past the deadline with no verdict, the case is ``expired`` and the
    held operation stays denied; the first such read records it in the audit trail.
    Another consumer's event, or a decision not held for review, answers 404.
    """
    view = await service.status(consumer, event_id)
    return ReviewStatusResponse(
        event_id=view.event_id,
        decision_audit_id=view.decision_audit_id,
        status=view.status.value,
        review_deadline=view.review_deadline.isoformat() if view.review_deadline else None,
        reason_code=view.reason_code,
        verdict=view.verdict.value if view.verdict else None,
        verdict_at=view.verdict_at.isoformat() if view.verdict_at else None,
        late=view.late,
    )
