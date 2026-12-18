"""Operator API (``/ops``) for the dashboard: authenticated by an operator key with a role.

Thin: authentication and role checks here, everything else in application services
(ADR-0038, ADR-0039). FinOps routes need role ``finops``; review routes need ``analyst``.
"""

import csv
import io
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field

from orchestrator.application.auth import OperatorAuthenticator
from orchestrator.application.inspection import AgentCostReport
from orchestrator.application.operations import (
    CaseDetail,
    CaseSummary,
    FinopsService,
    OpinionResult,
    OpsShowback,
    ReviewDesk,
    VerdictResult,
)
from orchestrator.application.review_status import ReviewStatusUnavailableError
from orchestrator.domain.case_history import DEFAULT_LIMIT, MAX_LIMIT, CaseHistory
from orchestrator.domain.operator import Operator, OperatorRole, authorize
from orchestrator.domain.primitives import Identifier
from orchestrator.domain.review import Verdict
from orchestrator.domain.showback import CSV_COLUMNS, csv_rows

router = APIRouter(prefix="/ops", tags=["ops"])


def _authenticator(request: Request) -> OperatorAuthenticator:
    authenticator: OperatorAuthenticator = request.app.state.operator_authenticator
    return authenticator


async def authenticated_operator(
    authenticator: Annotated[OperatorAuthenticator, Depends(_authenticator)],
    authorization: Annotated[str | None, Header()] = None,
) -> Operator:
    """The operator behind ``Authorization: Bearer aaop_...``; 401 otherwise."""
    return await authenticator.operator_for(authorization)


AuthenticatedOperator = Annotated[Operator, Depends(authenticated_operator)]


def require_role(*roles: OperatorRole) -> Callable[[Operator], Awaitable[Operator]]:
    """Dependency: the authenticated operator if its role is one of ``roles``; 403 otherwise."""
    allowed = frozenset(roles)

    async def dependency(operator: AuthenticatedOperator) -> Operator:
        return authorize(operator, allowed)

    return dependency


class OperatorView(BaseModel):
    operator_id: str
    role: OperatorRole


@router.get("/me", response_model=OperatorView)
async def me(operator: AuthenticatedOperator) -> OperatorView:
    """Who the key belongs to and its role; the dashboard shows the screens of that role."""
    return OperatorView(operator_id=operator.operator_id, role=operator.role)


Finops = Annotated[Operator, Depends(require_role(OperatorRole.FINOPS))]
Analyst = Annotated[Operator, Depends(require_role(OperatorRole.ANALYST))]
IdempotencyKey = Annotated[Identifier, Header(alias="Idempotency-Key")]
_PERIOD = r"^\d{4}-(0[1-9]|1[0-2])$"


def _finops(request: Request) -> FinopsService:
    service: FinopsService = request.app.state.finops
    return service


def _desk(request: Request) -> ReviewDesk:
    desk: ReviewDesk | None = getattr(request.app.state, "review_desk", None)
    if desk is None:
        raise ReviewStatusUnavailableError
    return desk


Desk = Annotated[ReviewDesk, Depends(_desk)]


@router.get(
    "/showback",
    response_model=OpsShowback,
    responses={200: {"content": {"text/csv": {}}}},
    summary="Recorded cost of every cost center in a budget month (FinOps)",
)
async def showback(
    _: Finops,
    service: Annotated[FinopsService, Depends(_finops)],
    period: Annotated[
        str | None,
        Query(pattern=_PERIOD, description="Budget month YYYY-MM (Brasília); default: now"),
    ] = None,
    format: Annotated[Literal["json", "csv"], Query()] = "json",
) -> OpsShowback | Response:
    report = await service.showback(period)
    if format == "json":
        return report
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for center in report.cost_centers:
        writer.writerows(csv_rows(center))
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="showback-{report.period}.csv"'},
    )


@router.get("/llm-costs", response_model=AgentCostReport, summary="LLM cost by agent (FinOps)")
async def llm_costs(
    _: Finops,
    service: Annotated[FinopsService, Depends(_finops)],
    limit: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> AgentCostReport:
    return await service.llm_costs(limit)


@router.get("/reviews", response_model=list[CaseSummary], summary="Manual-review queue")
async def review_queue(
    _: Analyst, desk: Desk, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[CaseSummary]:
    return await desk.queue(limit)


@router.get("/reviews/{event_id}", response_model=CaseDetail, summary="One pending case")
async def review_case(event_id: UUID, _: Analyst, desk: Desk) -> CaseDetail:
    return await desk.case(event_id)


@router.get(
    "/reviews/{event_id}/history",
    response_model=CaseHistory,
    summary="Earlier decisions of the pending case's subject (no subject or device id)",
)
async def review_history(
    event_id: UUID,
    _: Analyst,
    desk: Desk,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> CaseHistory:
    return await desk.history(event_id, limit)


class OpinionRequest(BaseModel):
    #: Ask again even if an opinion is cached (a new, billed run).
    refresh: bool = False


@router.post(
    "/reviews/{event_id}/opinion",
    response_model=OpinionResult,
    summary="Ask the case-review agent for an opinion (a suggestion, never the verdict)",
)
async def request_opinion(
    event_id: UUID,
    response: Response,
    idempotency_key: IdempotencyKey,
    operator: Analyst,
    desk: Desk,
    body: OpinionRequest | None = None,
) -> OpinionResult:
    refresh = body.refresh if body else False
    result = await desk.request_opinion(operator, event_id, idempotency_key, refresh=refresh)
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return OpinionResult.model_validate(result.response)


class VerdictRequest(BaseModel):
    verdict: Verdict
    #: Free text; personal data is masked before it is recorded.
    notes: str | None = Field(default=None, max_length=1000)


@router.post(
    "/reviews/{event_id}/verdict",
    response_model=VerdictResult,
    status_code=201,
    summary="Record the analyst's verdict (final, append-only)",
)
async def record_verdict(
    event_id: UUID,
    body: VerdictRequest,
    response: Response,
    idempotency_key: IdempotencyKey,
    operator: Analyst,
    desk: Desk,
) -> VerdictResult:
    result = await desk.record_verdict(
        operator, event_id, body.verdict, idempotency_key, notes=body.notes
    )
    response.headers["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return VerdictResult.model_validate(result.response)
