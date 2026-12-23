"""A fake orchestrator behind ``httpx.MockTransport``: the bank's HTTP adapter runs for real.

It mimics the contract the bank uses (decisions, challenges, review status), records every
request, and can be told the outcome of the next decisions or to be down. SYNTHETIC only.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx

API_KEY = "aao_demobank0_demo-bank-app-synthetic-not-secret-000"
PASSING = {"otp_sms": "123456", "otp_whatsapp": "123456", "transactional_password": "2468"}
PASSING_CAPTURES = {"capture-demo-ok", "capture-demo-bureau-ok"}
FAIL_SAFE = {
    "login": "deny",
    "pix": "deny",
    "credit_request": "manual_review",
    "profile_change": "deny",
}
FACTOR_OF = {
    "login": "otp_sms",
    "pix": "transactional_password",
    "credit_request": "otp_whatsapp",
    "profile_change": "face_biometrics",
}


@dataclass
class Plan:
    """The next decision's answer (consumed in order), else ``allow``."""

    outcome: str
    factor: str | None = None
    reason_codes: list[str] = field(default_factory=list)


@dataclass
class FakeChallenge:
    challenge_id: UUID
    event_id: UUID
    use_case: str
    factor: str
    expires_at: datetime
    remaining: int = 3
    status: str = "pending"
    dispatched: bool = False
    reason_codes: list[str] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        final = None
        if self.status == "passed":
            final = "allow"
        elif self.status in ("failed", "expired"):
            final = (
                "manual_review" if self.factor == "face_bureau_match" else FAIL_SAFE[self.use_case]
            )
        return {
            "challenge_id": str(self.challenge_id),
            "event_id": str(self.event_id),
            "status": self.status,
            "final_outcome": final,
            "required_assurance": "substantial",
            "active_factor": self.factor,
            "dispatched": self.dispatched,
            "remaining_attempts": self.remaining,
            "expires_at": self.expires_at.isoformat(),
            "reason_codes": self.reason_codes,
            "last_attempt": None,
            "attempt_cost_brl": "0.0000",
        }


class FakeOrchestrator:
    def __init__(self) -> None:
        self.plans: list[Plan] = []
        self.requests: list[httpx.Request] = []
        self.decisions: dict[str, dict[str, Any]] = {}
        self.decision_bodies: list[dict[str, Any]] = []
        self.challenges: dict[UUID, FakeChallenge] = {}
        self.reviews: dict[UUID, str] = {}
        self.down = False
        self.status_override: int | None = None
        self.reject: tuple[int, str] | None = None

    def plan(self, outcome: str, factor: str | None = None, codes: list[str] | None = None) -> None:
        self.plans.append(Plan(outcome, factor, codes or []))

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport(), base_url="http://orchestrator.test")

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("orchestrator is down (simulated)")
        if self.status_override is not None:
            return httpx.Response(self.status_override, json={"error": "INTERNAL"})
        if request.headers.get("Authorization") != f"Bearer {API_KEY}":
            return httpx.Response(401, json={"error": "UNAUTHENTICATED"})
        if self.reject is not None:
            status, code = self.reject
            return httpx.Response(status, json={"error": code, "message": "rejected"})
        parts = request.url.path.strip("/").split("/")
        if parts[:2] == ["v1", "decisions"] and len(parts) == 2:
            return self._decide(request)
        if parts[:2] == ["v1", "decisions"] and parts[-1] == "review":
            review = self.reviews.get(UUID(parts[2]))
            if review is None:
                return httpx.Response(404, json={"error": "NOT_FOUND"})
            return httpx.Response(200, json={"status": review, "review_deadline": None})
        if parts[:2] == ["v1", "challenges"]:
            return self._challenge(request, parts)
        return httpx.Response(404, json={"error": "NOT_FOUND"})  # pragma: no cover

    def _decide(self, request: httpx.Request) -> httpx.Response:
        key = request.headers["Idempotency-Key"]
        body = json.loads(request.content)
        self.decision_bodies.append(body)
        if key in self.decisions:
            return httpx.Response(
                200, json=self.decisions[key], headers={"Idempotent-Replayed": "true"}
            )
        plan = self.plans.pop(0) if self.plans else Plan("allow")
        use_case = body["use_case"]
        answer: dict[str, Any] = {
            "event_id": body["event_id"],
            "outcome": plan.outcome,
            "required_assurance": "substantial",
            "selected_factor": None,
            "reason_codes": plan.reason_codes,
            "score": 10,
            "confidence": 1.0,
            "degraded": False,
            "policy_version": "policy-v5",
            "scorer_version": "rules-v1",
            "enrichment_cost_brl": "0.0700",
            "estimated_factor_cost_brl": "0.0000",
            "estimated_total_cost_brl": "0.0700",
            "challenge_id": None,
            "challenge_expires_at": None,
            "review_deadline": None,
        }
        if plan.outcome == "step_up":
            factor = plan.factor or FACTOR_OF[use_case]
            challenge = FakeChallenge(
                challenge_id=uuid4(),
                event_id=UUID(body["event_id"]),
                use_case=use_case,
                factor=factor,
                expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
            self.challenges[challenge.challenge_id] = challenge
            answer |= {
                "selected_factor": factor,
                "challenge_id": str(challenge.challenge_id),
                "challenge_expires_at": challenge.expires_at.isoformat(),
            }
        if plan.outcome == "manual_review" and use_case == "pix":
            answer["review_deadline"] = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
            self.reviews[UUID(body["event_id"])] = "pending"
        if plan.outcome == "manual_review" and use_case == "credit_request":
            self.reviews[UUID(body["event_id"])] = "pending"
        self.decisions[key] = answer
        return httpx.Response(200, json=answer)

    def _challenge(self, request: httpx.Request, parts: list[str]) -> httpx.Response:
        challenge = self.challenges.get(UUID(parts[2]))
        if challenge is None:
            return httpx.Response(404, json={"error": "CHALLENGE_NOT_FOUND"})
        if request.method == "GET":
            return httpx.Response(200, json=challenge.view())
        if challenge.status != "pending":
            return httpx.Response(409, json={"error": "CHALLENGE_CLOSED"})
        if parts[-1] == "dispatch":
            challenge.dispatched = True
            return httpx.Response(200, json=challenge.view())
        body = json.loads(request.content)
        if body["factor"] != challenge.factor:
            return httpx.Response(422, json={"error": "CHALLENGE_WRONG_FACTOR"})
        answer = body["answer"]
        if PASSING.get(challenge.factor) == answer or answer in PASSING_CAPTURES:
            challenge.status = "passed"
        else:
            challenge.remaining -= 1
            if challenge.remaining == 0:
                challenge.status = "failed"
        return httpx.Response(200, json=challenge.view())
