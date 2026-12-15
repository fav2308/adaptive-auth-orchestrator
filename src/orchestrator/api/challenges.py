"""Challenge endpoints: thin HTTP layer over ChallengeService (no business logic here).

The consumer comes from the API key; a challenge of another consumer answers 404, exactly
like an unknown one. ``consumer_id`` may still be sent and must then match the key.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from orchestrator.api.auth import AuthenticatedConsumer, resolve_consumer
from orchestrator.application.challenge_service import ChallengeService
from orchestrator.domain.enums import FactorType
from orchestrator.domain.primitives import Identifier

router = APIRouter(prefix="/v1/challenges", tags=["challenges"])


class DispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_id: Identifier | None = None


class AttemptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_id: Identifier | None = None
    factor: FactorType
    answer: str = Field(
        min_length=1,
        max_length=256,
        description="OTP code, transactional password, or the biometric capture reference "
        "returned by the provider SDK. Never stored or logged.",
        repr=False,
    )


class LastAttempt(BaseModel):
    kind: str
    factor: str
    result: str


class ChallengeResponse(BaseModel):
    challenge_id: UUID
    event_id: UUID
    status: str
    final_outcome: str | None
    required_assurance: str
    active_factor: str
    dispatched: bool
    remaining_attempts: int
    expires_at: str
    reason_codes: list[str]
    last_attempt: LastAttempt | None
    attempt_cost_brl: str


def get_challenge_service(request: Request) -> ChallengeService:
    service: ChallengeService = request.app.state.challenge_service
    return service


Service = Annotated[ChallengeService, Depends(get_challenge_service)]
IdempotencyKey = Annotated[Identifier, Header(alias="Idempotency-Key")]


@router.get("/{challenge_id}", response_model=ChallengeResponse)
async def get_challenge(
    challenge_id: UUID,
    service: Service,
    consumer: AuthenticatedConsumer,
    consumer_id: Annotated[Identifier | None, Query()] = None,
) -> ChallengeResponse:
    owner = resolve_consumer(consumer, consumer_id)
    return ChallengeResponse.model_validate(await service.view(owner, challenge_id))


@router.post("/{challenge_id}/dispatch", response_model=ChallengeResponse)
async def dispatch_challenge(
    challenge_id: UUID,
    response: Response,
    idempotency_key: IdempotencyKey,
    service: Service,
    consumer: AuthenticatedConsumer,
    body: DispatchRequest | None = None,
) -> ChallengeResponse:
    owner = resolve_consumer(consumer, body.consumer_id if body else None)
    result = await service.dispatch(owner, challenge_id, idempotency_key)
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return ChallengeResponse.model_validate(result.response)


@router.post("/{challenge_id}/attempts", response_model=ChallengeResponse)
async def attempt_challenge(
    challenge_id: UUID,
    body: AttemptRequest,
    response: Response,
    idempotency_key: IdempotencyKey,
    service: Service,
    consumer: AuthenticatedConsumer,
) -> ChallengeResponse:
    owner = resolve_consumer(consumer, body.consumer_id)
    result = await service.verify(owner, challenge_id, body.factor, body.answer, idempotency_key)
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return ChallengeResponse.model_validate(result.response)
