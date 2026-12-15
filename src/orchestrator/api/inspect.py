"""Local inspection page: read-only views of decisions, costs and audit integrity.

Mounted only when ``AAO_INSPECT_ENABLED=true``. It has no authentication and must never be
enabled in production. The page itself calls ``POST /v1/decisions`` to run scenarios.
"""

from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from orchestrator.adapters.demo_profiles import SCENARIOS, Scenario
from orchestrator.application.inspection import (
    ChainStatus,
    CostReport,
    DecisionView,
    InspectionService,
)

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


@router.get("/api/costs", response_model=CostReport)
async def costs(inspection: Inspection) -> CostReport:
    return await inspection.cost_report()


@router.get("/api/audit/verify", response_model=ChainStatus)
async def verify_audit(inspection: Inspection) -> ChainStatus:
    return await inspection.verify_audit_chain()


@router.get("/api/scenarios", response_model=list[Scenario])
async def scenarios() -> list[Scenario]:
    return list(SCENARIOS)
