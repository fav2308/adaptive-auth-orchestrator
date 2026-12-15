"""Challenge endpoints: thin HTTP layer over ChallengeService (no business logic here).

Until per-consumer API keys arrive (Phase 2 step 7) the caller states its ``consumer_id``;
a challenge of another consumer answers 404, exactly like an unknown one.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from orchestrator.application.challenge_service import ChallengeService
from orchestrator.domain.enums import FactorType
from orchestrator.domain.primitives import Identifier

router = APIRouter(prefix="/v1/challenges", tags=["challenges"])


class DispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_id: Identifier


class AttemptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_id: Identifier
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
    challenge_id: UUID, consumer_id: Annotated[Identifier, Query()], service: Service
) -> ChallengeResponse:
    return ChallengeResponse.model_validate(await service.view(consumer_id, challenge_id))


@router.post("/{challenge_id}/dispatch", response_model=ChallengeResponse)
async def dispatch_challenge(
    challenge_id: UUID,
    body: DispatchRequest,
    response: Response,
    idempotency_key: IdempotencyKey,
    service: Service,
) -> ChallengeResponse:
    result = await service.dispatch(body.consumer_id, challenge_id, idempotency_key)
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return ChallengeResponse.model_validate(result.response)


@router.post("/{challenge_id}/attempts", response_model=ChallengeResponse)
async def attempt_challenge(
    challenge_id: UUID,
    body: AttemptRequest,
    response: Response,
    idempotency_key: IdempotencyKey,
    service: Service,
) -> ChallengeResponse:
    result = await service.verify(
        body.consumer_id, challenge_id, body.factor, body.answer, idempotency_key
    )
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return ChallengeResponse.model_validate(result.response)
