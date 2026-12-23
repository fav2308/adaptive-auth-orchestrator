"""The orchestrator over HTTP (httpx), as consumer ``bank-app`` with ``BANK_AAO_API_KEY``.

The only link between the bank and the orchestrator (ADR-0052 §1). Fail-safe (§5): a
transport error, a timeout, a 5xx, or a 401/403 for the bank's own key is
``OrchestratorUnavailableError``, so the caller never fails open. Other 4xx answers are
``OrchestratorRejectedError`` with the orchestrator's error code (never a value). The
``Idempotency-Key`` of the app's request is forwarded unchanged.
"""

from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

from bank_sim.ports.orchestrator import (
    ChallengeView,
    Decision,
    DecisionRequest,
    OrchestratorRejectedError,
    OrchestratorUnavailableError,
    ReviewStatus,
)

#: Answers that mean "no decision could be had", whatever the request.
_UNAVAILABLE_STATUSES = frozenset({401, 403})


def _parse[M: BaseModel](model: type[M], body: dict[str, Any] | None) -> M:
    """An answer that does not fit the contract is no decision at all (fail-safe)."""
    try:
        return model.model_validate(body)
    except ValidationError:
        raise OrchestratorUnavailableError(f"answer does not fit {model.__name__}") from None


class HttpOrchestrator:
    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {api_key}"}

    async def _send(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        not_found_ok: bool = False,
    ) -> dict[str, Any] | None:
        headers = dict(self._headers)
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        try:
            response = await self._client.request(method, path, json=json, headers=headers)
        except httpx.HTTPError as exc:
            raise OrchestratorUnavailableError(type(exc).__name__) from None
        if response.status_code >= 500 or response.status_code in _UNAVAILABLE_STATUSES:
            raise OrchestratorUnavailableError(f"HTTP {response.status_code}")
        if response.status_code == 404 and not_found_ok:
            return None
        try:
            body = response.json()
        except ValueError:
            raise OrchestratorUnavailableError("answer is not JSON") from None
        if response.status_code >= 400:
            code = body.get("error") if isinstance(body, dict) else None
            raise OrchestratorRejectedError(response.status_code, str(code or "REJECTED"))
        if not isinstance(body, dict):
            raise OrchestratorUnavailableError("answer is not an object")
        return body

    async def decide(self, request: DecisionRequest, idempotency_key: str) -> Decision:
        body = await self._send(
            "POST", "/v1/decisions", json=request.body(), idempotency_key=idempotency_key
        )
        return _parse(Decision, body)

    async def challenge(self, challenge_id: UUID) -> ChallengeView:
        body = await self._send("GET", f"/v1/challenges/{challenge_id}")
        return _parse(ChallengeView, body)

    async def dispatch(self, challenge_id: UUID, idempotency_key: str) -> ChallengeView:
        body = await self._send(
            "POST",
            f"/v1/challenges/{challenge_id}/dispatch",
            json={},
            idempotency_key=idempotency_key,
        )
        return _parse(ChallengeView, body)

    async def attempt(
        self, challenge_id: UUID, factor: str, answer: str, idempotency_key: str
    ) -> ChallengeView:
        body = await self._send(
            "POST",
            f"/v1/challenges/{challenge_id}/attempts",
            json={"factor": factor, "answer": answer},
            idempotency_key=idempotency_key,
        )
        return _parse(ChallengeView, body)

    async def review(self, event_id: UUID) -> ReviewStatus | None:
        body = await self._send("GET", f"/v1/decisions/{event_id}/review", not_found_ok=True)
        return None if body is None else _parse(ReviewStatus, body)
