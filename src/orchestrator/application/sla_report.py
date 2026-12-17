"""Provider SLA report over the lake's ``provider_calls`` (ADR-0030, step 3).

For each month (UTC), provider and service it measures what the contract promises:

- availability: share of calls that answered (``ok``); a timeout or an error did not;
- latency p95 and p99 over the calls that did not fail outright (a timeout counts with the
  time waited, which is the contracted p99, so slowness shows);
- timeout rate: the timeout is the contracted p99, so more than 1% of timeouts breaks it;
- factors only: the success rate (dispatch delivered, verification answered).

A month whose availability falls in a credit tier gets an estimated credit: the tier's rate
times that month's spend with the provider for the service (``cost_events``). It is an
estimate for the conversation with the provider (product-owner answer D), never an entry in
the cost ledger. The report only reports and alerts (answer C-i): it changes no routing.
"""

from datetime import datetime
from decimal import Decimal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from orchestrator.adapters.sla_catalog_file import select_sla
from orchestrator.domain.sla import ProviderSla, SlaCatalog

_FROZEN = ConfigDict(frozen=True, extra="forbid")
#: A timeout waits for the contracted p99, so at most 1% of calls may reach it.
MAX_TIMEOUT_RATE = Decimal("0.01")
#: Below this many calls in a month a line is shown but not judged (no breach, no credit).
DEFAULT_MIN_CALLS = 100
_RATE = Decimal("0.0001")
#: Status values are ProviderStatus (ok, timeout, error); a timeout counts toward latency.
_CALLS_SQL = (
    "SELECT strftime(called_at, '%Y-%m') AS month, provider, service, min(called_at), "
    "max(called_at), count(*), count(*) FILTER (WHERE status = 'ok'), "
    "count(*) FILTER (WHERE status = 'timeout'), count(*) FILTER (WHERE status = 'error'), "
    "quantile_cont(latency_ms, 0.95) FILTER (WHERE status <> 'error'), "
    "quantile_cont(latency_ms, 0.99) FILTER (WHERE status <> 'error') "
    "FROM provider_calls WHERE ? IS NULL OR strftime(called_at, '%Y-%m') = ? "
    "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
)
_MONEY = Decimal("0.0001")


class SlaLine(BaseModel):
    model_config = _FROZEN

    month: str
    provider: str
    service: str
    #: The contract in force at the month's first call; ``None`` when there is none.
    sla_version: str | None
    contract: ProviderSla | None
    calls: int
    ok: int
    timeouts: int
    errors: int
    availability: Decimal
    timeout_rate: Decimal
    p95_ms: float | None
    p99_ms: float | None
    spend_brl: Decimal
    credit_rate: Decimal
    estimated_credit_brl: Decimal
    #: False when the month has fewer calls than ``min_calls``: shown, not judged.
    judged: bool
    breaches: list[str]


class SlaReport(BaseModel):
    model_config = _FROZEN

    start: datetime
    end: datetime
    min_calls: int = Field(ge=0)
    lines: list[SlaLine]

    @property
    def breaches(self) -> int:
        return sum(len(line.breaches) for line in self.lines)

    @property
    def estimated_credit_brl(self) -> Decimal:
        return sum((line.estimated_credit_brl for line in self.lines), Decimal(0))


def _tables(connection: duckdb.DuckDBPyConnection) -> set[str]:
    return {
        str(r[0])
        for r in connection.execute("SELECT table_name FROM information_schema.tables").fetchall()
    }


def _rate(part: int, whole: int) -> Decimal:
    return (Decimal(part) / Decimal(whole)).quantize(_RATE)


def _contract(
    catalogs: tuple[SlaCatalog, ...], version: str | None, at: datetime, provider: str, service: str
) -> tuple[str | None, ProviderSla | None]:
    if version is None:
        try:
            catalog = select_sla(catalogs, at=at)
        except ValueError:
            return None, None
    else:
        catalog = select_sla(catalogs, version=version)
    return catalog.sla_version, catalog.for_provider(provider, service)


def _breaches(line: SlaLine, sla: ProviderSla) -> list[str]:
    found = []
    if line.availability < sla.availability:
        found.append(f"availability {line.availability:.2%} < {sla.availability:.2%}")
    if line.p95_ms is not None and line.p95_ms > sla.p95_ms:
        found.append(f"p95 {line.p95_ms:.0f} ms > {sla.p95_ms} ms")
    if line.p99_ms is not None and line.p99_ms > sla.p99_ms:
        found.append(f"p99 {line.p99_ms:.0f} ms > {sla.p99_ms} ms")
    if line.timeout_rate > MAX_TIMEOUT_RATE:
        found.append(f"timeouts {line.timeout_rate:.2%} > {MAX_TIMEOUT_RATE:.0%}")
    if sla.min_success_rate is not None and line.availability < sla.min_success_rate:
        found.append(f"success {line.availability:.2%} < {sla.min_success_rate:.2%}")
    return found


def build_report(
    connection: duckdb.DuckDBPyConnection,
    catalogs: tuple[SlaCatalog, ...],
    *,
    sla_version: str | None = None,
    month: str | None = None,
    min_calls: int = DEFAULT_MIN_CALLS,
) -> SlaReport:
    """One line per month, provider and service in the lake (optionally a single month)."""
    tables = _tables(connection)
    if "provider_calls" not in tables:
        msg = "no provider calls in the lake (export it first: lake export)"
        raise ValueError(msg)
    if sla_version is not None:
        select_sla(catalogs, version=sla_version)  # unknown version: fail before reading
    rows = connection.execute(_CALLS_SQL, [month, month]).fetchall()
    if not rows:
        msg = f"no provider calls in the lake for {month}" if month else "no provider calls"
        raise ValueError(msg)
    spend: dict[tuple[str, str, str], Decimal] = {}
    if "cost_events" in tables:
        spend = {
            (str(m), str(p), str(i)): Decimal(c)
            for m, p, i, c in connection.execute(
                "SELECT strftime(occurred_at, '%Y-%m'), provider, item, sum(cost_brl) "
                "FROM cost_events GROUP BY 1, 2, 3"
            ).fetchall()
        }

    lines = []
    for m, provider, service, first, _, calls, ok, timeouts, errors, p95, p99 in rows:
        version, sla = _contract(catalogs, sla_version, first, str(provider), str(service))
        line_spend = spend.get((str(m), str(provider), str(service)), Decimal(0))
        availability = _rate(int(ok), int(calls))
        judged = sla is not None and int(calls) >= min_calls
        credit_rate = sla.credit_rate(availability) if sla is not None and judged else Decimal(0)
        line = SlaLine(
            month=str(m),
            provider=str(provider),
            service=str(service),
            sla_version=version,
            contract=sla,
            calls=int(calls),
            ok=int(ok),
            timeouts=int(timeouts),
            errors=int(errors),
            availability=availability,
            timeout_rate=_rate(int(timeouts), int(calls)),
            p95_ms=None if p95 is None else float(p95),
            p99_ms=None if p99 is None else float(p99),
            spend_brl=line_spend,
            credit_rate=credit_rate,
            estimated_credit_brl=(credit_rate * line_spend).quantize(_MONEY),
            judged=judged,
            breaches=[],
        )
        if judged and sla is not None:
            line = line.model_copy(update={"breaches": _breaches(line, sla)})
        lines.append(line)
    return SlaReport(
        start=min(r[3] for r in rows),
        end=max(r[4] for r in rows),
        min_calls=min_calls,
        lines=lines,
    )


def _ms(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}"


def render_markdown(report: SlaReport) -> str:
    verdict = (
        f"**{report.breaches} breaches.** Report only: no routing changes (ADR-0030)."
        if report.breaches
        else "**Every judged contract met.**"
    )
    lines = [
        "# Provider SLA report (SYNTHETIC data)",
        "",
        f"- Window (UTC): {report.start.isoformat()} .. {report.end.isoformat()}",
        f"- Lines with fewer than {report.min_calls} calls are shown but not judged",
        f"- {verdict}",
        f"- Estimated service credits: R$ {report.estimated_credit_brl:.4f} (estimate to "
        "claim with the provider; not in the cost ledger)",
        "",
        "## By month, provider and service",
        "",
        "| Month | Provider | Service | Contract | Calls | Availability | Timeouts | "
        "p95 ms | p99 ms | Spend R$ | Credit R$ | Breaches |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for line in report.lines:
        if line.contract is None:
            contract, status = "none", "no contract"
        else:
            sla = line.contract
            contract = (
                f"{line.sla_version}: {sla.availability:.2%}, p95 {sla.p95_ms}, p99 {sla.p99_ms}"
            )
            if sla.min_success_rate is not None:
                contract += f", success {sla.min_success_rate:.0%}"
            status = "; ".join(line.breaches) or "met" if line.judged else "not judged (sample)"
        lines.append(
            f"| {line.month} | {line.provider} | {line.service} | {contract} | {line.calls} | "
            f"{line.availability:.2%} | {line.timeout_rate:.2%} | {_ms(line.p95_ms)} | "
            f"{_ms(line.p99_ms)} | {line.spend_brl:.4f} | {line.estimated_credit_brl:.4f} | "
            f"{status} |"
        )
    return "\n".join(lines) + "\n"
