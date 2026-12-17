"""POST /v1/decisions and GET /v1/decisions/{event_id}/explanation: thin HTTP layer.

No business logic here: decisions come from DecisionService, explanations from the
out-of-band explainer agent (ADR-0020), which never changes a decision.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from orchestrator.agents.explainer import ExplainerDisabledError, ExplanationService
from orchestrator.api.auth import AuthenticatedConsumer, resolve_consumer
from orchestrator.application.decision_service import DecisionService
from orchestrator.domain.context import ConsumptionContext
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

    def to_event(self, idempotency_key: str, consumer_id: str) -> AuthEvent:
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
            network_id=self.network_id,
            location=self.location,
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


@router.post("/decisions", response_model=DecisionResponse)
async def create_decision(
    body: DecisionRequest,
    response: Response,
    idempotency_key: Annotated[Identifier, Header(alias="Idempotency-Key")],
    service: Annotated[DecisionService, Depends(get_decision_service)],
    consumer: AuthenticatedConsumer,
) -> DecisionResponse:
    consumer_id = resolve_consumer(consumer, body.consumer_id)
    try:
        event = body.to_event(idempotency_key, consumer_id)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False)) from exc
    result = await service.decide(event)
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
