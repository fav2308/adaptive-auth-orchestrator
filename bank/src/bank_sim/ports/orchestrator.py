"""The orchestrator, as the bank sees it: an HTTP contract (ADR-0052 §1). No import of it."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

#: The orchestrator's outcomes (FR-4). Anything else does not fit the contract: the adapter
#: answers ``OrchestratorUnavailableError`` (deny or 503), never a 500 (QA 5.3 m1).
Outcome = Literal["allow", "step_up", "deny", "manual_review"]
ChallengeState = Literal["pending", "passed", "failed", "expired"]
ReviewState = Literal["pending", "released", "denied", "expired"]


class OrchestratorUnavailableError(Exception):
    """Unreachable, timed out, 5xx, or refused the bank's key: no decision. Never fail open."""


class OrchestratorRejectedError(Exception):
    """A 4xx about the request itself (e.g. ``INVALID_APP_SIGNALS``). Carries no value."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"orchestrator answered {status} {code}")
        self.status = status
        self.code = code


class DecisionRequest(BaseModel):
    """``POST /v1/decisions`` as the bank sends it (consumer ``bank-app`` from the key)."""

    model_config = ConfigDict(frozen=True)

    event_id: UUID
    cost_center: str
    business_unit: str
    use_case: str
    channel: str = "app"
    subject_id: str
    device_id: str
    value_brl: Decimal | None = None
    timestamp: datetime
    customer_document: str | None = None
    app_signals: dict[str, Any] | None = None

    def body(self) -> dict[str, Any]:
        body: dict[str, Any] = self.model_dump(mode="json", exclude_none=True)
        if self.value_brl is not None:
            body["value_brl"] = f"{self.value_brl:.2f}"
        return body


class Decision(BaseModel):
    """The fields of the orchestrator's answer the bank uses; reason codes stay in the bank."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    event_id: UUID
    outcome: Outcome
    policy_version: str | None = None
    selected_factor: str | None = None
    reason_codes: list[str] = []
    challenge_id: UUID | None = None
    challenge_expires_at: datetime | None = None
    review_deadline: datetime | None = None


class ChallengeView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    challenge_id: UUID
    event_id: UUID
    status: ChallengeState
    final_outcome: Outcome | None = None
    active_factor: str
    dispatched: bool
    remaining_attempts: int
    expires_at: datetime
    reason_codes: list[str] = []


class ReviewStatus(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    status: ReviewState
    review_deadline: datetime | None = None


class Orchestrator(Protocol):
    async def decide(self, request: DecisionRequest, idempotency_key: str) -> Decision: ...

    async def challenge(self, challenge_id: UUID) -> ChallengeView: ...

    async def dispatch(self, challenge_id: UUID, idempotency_key: str) -> ChallengeView: ...

    async def attempt(
        self, challenge_id: UUID, factor: str, answer: str, idempotency_key: str
    ) -> ChallengeView: ...

    async def review(self, event_id: UUID) -> ReviewStatus | None:
        """The review status of a held decision; ``None`` when it has none (404)."""
        ...
