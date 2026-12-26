"""Operator API (``/ops``) for the dashboard: authenticated by an operator key with a role.

Thin: authentication and role checks here, everything else in application services
(ADR-0038, ADR-0039). FinOps routes need role ``finops``; review routes need ``analyst``.
"""

import csv
import io
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from orchestrator.application.auth import OperatorAuthenticator
from orchestrator.application.customer_search import CustomerSearch, SearchResult
from orchestrator.application.decision_explorer import DecisionExplorer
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
from orchestrator.application.overview import OverviewService
from orchestrator.application.review_status import ReviewStatusUnavailableError
from orchestrator.domain.case_history import DEFAULT_LIMIT, MAX_LIMIT, CaseHistory
from orchestrator.domain.cost_series import CostExplorerReport
from orchestrator.domain.decision_search import DEFAULT_LIMIT as PAGE_DEFAULT
from orchestrator.domain.decision_search import MAX_LIMIT as PAGE_MAX
from orchestrator.domain.decision_search import DecisionPage, DecisionQuery, Origin
from orchestrator.domain.decision_trace import DecisionTrace
from orchestrator.domain.operator import Operator, OperatorRole, authorize
from orchestrator.domain.overview import (
    DEFAULT_WINDOW_DAYS,
    MAX_WINDOW_DAYS,
    AnalystOverview,
    FinopsOverview,
)
from orchestrator.domain.policy_view import PolicyOverview, policy_overview
from orchestrator.domain.primitives import Identifier
from orchestrator.domain.review import Verdict
from orchestrator.domain.showback import CSV_COLUMNS, csv_rows
from orchestrator.ports.policy_registry import PolicyRegistry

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
AnyRole = Annotated[Operator, Depends(require_role(OperatorRole.ANALYST, OperatorRole.FINOPS))]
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


@router.get(
    "/costs",
    response_model=CostExplorerReport,
    summary="A month day by day: by category, by cost center with its forecast, by item (FinOps)",
)
async def cost_explorer(
    _: Finops,
    service: Annotated[FinopsService, Depends(_finops)],
    period: Annotated[
        str | None,
        Query(pattern=_PERIOD, description="Budget month YYYY-MM (Brasília); default: now"),
    ] = None,
) -> CostExplorerReport:
    return await service.cost_explorer(period)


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


def _explorer(request: Request) -> DecisionExplorer:
    explorer: DecisionExplorer = request.app.state.explorer
    return explorer


Explorer = Annotated[DecisionExplorer, Depends(_explorer)]
_SLUG = r"^[a-z0-9][a-z0-9_.-]{0,63}$"
_CODE = r"^[A-Z0-9_]{1,64}$"


@router.get(
    "/decisions",
    response_model=DecisionPage,
    summary="Search decisions, most recent first (analyst and FinOps)",
)
async def search_decisions(
    _: AnyRole,
    explorer: Explorer,
    use_case: Annotated[str | None, Query(pattern=_SLUG)] = None,
    outcome: Annotated[str | None, Query(pattern=_SLUG)] = None,
    consumer_id: Annotated[str | None, Query(pattern=_SLUG)] = None,
    cost_center: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_.-]{1,64}$")] = None,
    reason_code: Annotated[str | None, Query(pattern=_CODE)] = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    max_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    since: Annotated[datetime | None, Query()] = None,
    until: Annotated[datetime | None, Query()] = None,
    origin: Annotated[
        Origin | None,
        Query(
            description="app: the bank app's sensors; scenario: its demo panel (SYNTHETIC); "
            "other: no app signals (ADR-0052)"
        ),
    ] = None,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=PAGE_MAX)] = PAGE_DEFAULT,
) -> DecisionPage:
    try:
        query = DecisionQuery(
            use_case=use_case,
            outcome=outcome,
            consumer_id=consumer_id,
            cost_center=cost_center,
            reason_code=reason_code,
            min_score=min_score,
            max_score=max_score,
            since=since,
            until=until,
            origin=origin,
        )
    except ValidationError as exc:  # crossed ranges, or a time without a zone: 422
        raise RequestValidationError(exc.errors(include_url=False, include_context=False)) from exc
    return await explorer.search(query, before=before, limit=limit)


@router.get(
    "/decisions/{event_id}/trace",
    response_model=DecisionTrace,
    summary="One decision step by step, with latency and cost (analyst and FinOps)",
)
async def decision_trace(event_id: UUID, _: AnyRole, explorer: Explorer) -> DecisionTrace:
    return await explorer.trace(event_id)


def _overview(request: Request) -> OverviewService:
    service: OverviewService = request.app.state.overview
    return service


Overview = Annotated[OverviewService, Depends(_overview)]


@router.get(
    "/overview/analyst",
    response_model=AnalystOverview,
    summary="Queue health, verdicts and agreement with the agent (analyst)",
)
async def analyst_overview(
    _: Analyst,
    service: Overview,
    days: Annotated[int, Query(ge=1, le=MAX_WINDOW_DAYS)] = DEFAULT_WINDOW_DAYS,
) -> AnalystOverview:
    return await service.analyst(days)


@router.get(
    "/overview/finops",
    response_model=FinopsOverview,
    summary="Spend, burn rate and secured authentications per BRL of a month (FinOps)",
)
async def finops_overview(
    _: Finops,
    service: Overview,
    period: Annotated[
        str | None,
        Query(pattern=_PERIOD, description="Budget month YYYY-MM (Brasília); default: now"),
    ] = None,
) -> FinopsOverview:
    return await service.finops_month(period)


def _policies(request: Request) -> PolicyRegistry:
    registry: PolicyRegistry = request.app.state.policies
    return registry


@router.get(
    "/policies",
    response_model=PolicyOverview,
    summary="The active and shadow policies with the security floors, read-only (both roles)",
)
async def policies(
    _: AnyRole, registry: Annotated[PolicyRegistry, Depends(_policies)]
) -> PolicyOverview:
    """What the critical path reads now. Changing it stays in the CLI (ADR-0048)."""
    return policy_overview(registry.current())


def _search(request: Request) -> CustomerSearch:
    search: CustomerSearch = request.app.state.search
    return search


class SearchRequest(BaseModel):
    """In the body, never in the URL: a CPF must not reach an access log."""

    model_config = ConfigDict(extra="forbid")

    query: SecretStr = Field(
        description="A CPF (digits or 000.000.000-00), or a case id or its start"
    )
    limit: int = Field(default=20, ge=1, le=100)


@router.post(
    "/search",
    response_model=SearchResult,
    summary="Find a customer's decisions by CPF, or a case by its id (analyst)",
)
async def search(
    body: SearchRequest,
    operator: Analyst,
    service: Annotated[CustomerSearch, Depends(_search)],
) -> SearchResult:
    """A CPF search is recorded in the audit trail (who, when, the blind index), never the CPF.

    The CPF comes back masked only. ``kind`` says what the query was taken for:
    ``cpf``, ``case``, ``invalid_cpf`` (bad check digits) or ``unrecognized``.
    """
    return await service.search(operator.operator_id, body.query.get_secret_value(), body.limit)
