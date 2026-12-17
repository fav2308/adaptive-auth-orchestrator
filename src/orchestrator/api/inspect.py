"""Local inspection page: decisions, challenges, budgets, costs, agents and audit integrity.

Mounted only when ``AAO_INSPECT_ENABLED=true``. It has no authentication and must never be
enabled in production. The page itself calls the real API (decisions, challenges) with the
public SYNTHETIC demo keys to run scenarios and answer challenges.
"""

from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from orchestrator.adapters.demo_profiles import (
    DEMO_API_KEYS,
    DEMO_BIOMETRIC_CAPTURES,
    SCENARIOS,
    Scenario,
)
from orchestrator.adapters.factor_simulators import DEMO_OTP_CODE, DEMO_TRANSACTIONAL_PASSWORD
from orchestrator.application.inspection import (
    AgentCostReport,
    AgentRunView,
    ChainStatus,
    ChallengeView,
    CostReport,
    DecisionView,
    InspectionService,
)
from orchestrator.domain.enums import FactorType
from orchestrator.domain.showback import ShowbackReport

router = APIRouter(prefix="/inspect", tags=["inspect (local only)"])

_PAGE = Path(__file__).parent / "static" / "inspect.html"


def get_inspection(request: Request) -> InspectionService:
    service: InspectionService = request.app.state.inspection
    return service


Inspection = Annotated[InspectionService, Depends(get_inspection)]


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def page() -> HTMLResponse:
    return HTMLResponse(_PAGE.read_text(encoding="utf-8"))


@router.get("/api/decisions", response_model=list[DecisionView])
async def recent_decisions(
    inspection: Inspection, limit: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[DecisionView]:
    return await inspection.recent_decisions(limit)


@router.get("/api/decisions/{event_id}")
async def decision_detail(event_id: UUID, inspection: Inspection) -> list[dict[str, Any]]:
    entries = await inspection.decision_detail(event_id)
    if not entries:
        raise HTTPException(status_code=404, detail="no audit entries for this event")
    return [e.model_dump(mode="json") for e in entries]


@router.get("/api/agents/runs", response_model=list[AgentRunView])
async def agent_runs(
    inspection: Inspection,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    agent: Annotated[str | None, Query(max_length=64)] = None,
) -> list[AgentRunView]:
    return await inspection.agent_runs(limit, agent)


@router.get("/api/agents/runs/{run_id}")
async def agent_run(run_id: UUID, inspection: Inspection) -> dict[str, Any]:
    detail = await inspection.agent_run(run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="no agent run with this id")
    return detail


@router.get("/api/agents/costs", response_model=AgentCostReport)
async def agent_costs(
    inspection: Inspection, limit: Annotated[int, Query(ge=1, le=5000)] = 500
) -> AgentCostReport:
    return await inspection.agent_costs(limit)


@router.get("/api/costs", response_model=CostReport)
async def costs(inspection: Inspection) -> CostReport:
    return await inspection.cost_report()


@router.get("/api/audit/verify", response_model=ChainStatus)
async def verify_audit(inspection: Inspection) -> ChainStatus:
    return await inspection.verify_audit_chain()


class DemoAnswers(BaseModel):
    """Public SYNTHETIC values the page uses to answer challenges like a user would."""

    api_keys: dict[str, str]
    #: factor -> {"correct": ..., "wrong": ...}
    answers: dict[str, dict[str, str]]


def _capture(passes: bool) -> str:
    return next(ref for ref, ok in DEMO_BIOMETRIC_CAPTURES.items() if ok is passes)


@router.get("/api/demo", response_model=DemoAnswers)
async def demo_answers() -> DemoAnswers:
    otp = {"correct": DEMO_OTP_CODE, "wrong": "000000"}
    return DemoAnswers(
        api_keys=dict(DEMO_API_KEYS),
        answers={
            FactorType.OTP_WHATSAPP.value: otp,
            FactorType.OTP_SMS.value: otp,
            FactorType.TRANSACTIONAL_PASSWORD.value: {
                "correct": DEMO_TRANSACTIONAL_PASSWORD,
                "wrong": "0000",
            },
            FactorType.FACE_BIOMETRICS.value: {
                "correct": _capture(passes=True),
                "wrong": _capture(passes=False),
            },
        },
    )


@router.get("/api/challenges", response_model=list[ChallengeView])
async def recent_challenges(
    inspection: Inspection, limit: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[ChallengeView]:
    return await inspection.recent_challenges(limit)


@router.get("/api/budgets", response_model=list[ShowbackReport])
async def budgets(
    inspection: Inspection,
    period: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
) -> list[ShowbackReport]:
    return await inspection.budgets(period)


@router.get("/api/scenarios", response_model=list[Scenario])
async def scenarios() -> list[Scenario]:
    return list(SCENARIOS)
