"""Showback endpoint: thin HTTP layer over ShowbackService (no business logic here).

``GET /v1/showback?period=YYYY-MM`` returns the report of the caller's cost center (the API
key decides it). ``format=csv`` returns the same lines as CSV for spreadsheets and finance.
"""

import csv
import io
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from orchestrator.api.auth import AuthenticatedConsumer
from orchestrator.application.showback import ShowbackService
from orchestrator.domain.showback import CSV_COLUMNS, ShowbackReport, csv_rows

router = APIRouter(prefix="/v1/showback", tags=["showback"])

_PERIOD = r"^\d{4}-(0[1-9]|1[0-2])$"


def _service(request: Request) -> ShowbackService:
    service: ShowbackService = request.app.state.showback
    return service


@router.get(
    "",
    response_model=ShowbackReport,
    responses={200: {"content": {"text/csv": {}}}},
    summary="Recorded cost of the caller's cost center in a budget month",
)
async def showback(
    consumer_id: AuthenticatedConsumer,
    service: Annotated[ShowbackService, Depends(_service)],
    period: Annotated[
        str | None,
        Query(pattern=_PERIOD, description="Budget month YYYY-MM (Brasília); default: now"),
    ] = None,
    format: Annotated[Literal["json", "csv"], Query()] = "json",
) -> ShowbackReport | Response:
    report = await service.report(consumer_id, period)
    if format == "json":
        return report
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    writer.writerows(csv_rows(report))
    filename = f"showback-{report.cost_center}-{report.period}.csv"
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
