"""Shadow policy report over the lake's ``decisions`` (ADR-0029, step 3).

Reads the decisions exported from the audit trail (ADR-0014) for one shadow policy version
and checks the promotion criteria the product owner approved:

1. at least ``min_days`` in shadow;
2. the manual reviews the shadow would add fit the review team's capacity (per day);
3. the p95 decision latency stays under ``max_p95_latency_ms`` with the shadow running;
4. no divergence toward a more permissive decision than the active one (a review replaced by
   a face challenge under an approved rule, ADR-0031, is reported apart and does not count);
5. the shadow fails (error or timeout) on less than ``max_error_rate`` of the decisions.

The report never promotes anything: activation stays ``policies activate --approved-by``.
"""

from datetime import datetime
from decimal import Decimal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from orchestrator.domain.shadow import REVIEW_TO_FACE_REASONS, DivergenceKind

_FROZEN = ConfigDict(frozen=True, extra="forbid")
_KINDS = tuple(k.value for k in DivergenceKind)
#: Examples listed per more-permissive divergence, to investigate them in ``/inspect``.
MAX_EXAMPLES = 10


class ShadowCriteria(BaseModel):
    model_config = _FROZEN

    review_capacity_per_day: int = Field(ge=0)
    min_days: float = Field(default=14, gt=0)
    max_p95_latency_ms: int = Field(default=300, gt=0)
    max_error_rate: Decimal = Field(default=Decimal("0.01"), ge=0, le=1)


class UseCaseLine(BaseModel):
    model_config = _FROZEN

    use_case: str
    decisions: int
    #: Count per divergence kind (every kind present, zero included).
    kinds: dict[str, int]
    added_reviews: int
    active_factor_cost_brl: Decimal
    shadow_factor_cost_brl: Decimal


class CriterionResult(BaseModel):
    model_config = _FROZEN

    name: str
    passed: bool
    detail: str


class ShadowReport(BaseModel):
    model_config = _FROZEN

    shadow_version: str
    active_versions: list[str]
    start: datetime
    end: datetime
    days: float
    decisions: int
    by_use_case: list[UseCaseLine]
    kinds: dict[str, int]
    errors: dict[str, int]
    error_rate: Decimal
    #: Decisions the shadow sends to manual review and the active policy does not.
    added_reviews: int
    added_reviews_by_reason: dict[str, int]
    added_reviews_per_day: Decimal
    added_reviews_peak_day: int
    #: Shadow decisions that assumed the SIM unchanged (the carrier was not asked).
    sim_skipped: int
    #: Factor cost estimates over the decisions where the shadow answered.
    active_factor_cost_brl: Decimal
    shadow_factor_cost_brl: Decimal
    latency_p50_ms: float
    latency_p95_ms: float
    latency_max_ms: int
    more_permissive_examples: list[str]
    criteria: list[CriterionResult]
    #: Active manual reviews the shadow replaces with a face challenge (ADR-0031), per rule
    #: reason code, and the first ones, to sample them in ``/inspect``. Defaults keep reports
    #: saved before them loadable.
    replaced_reviews: int = 0
    replaced_reviews_per_day: Decimal = Decimal(0)
    replaced_reviews_by_reason: dict[str, int] = Field(default_factory=dict)
    review_to_face_examples: list[str] = Field(default_factory=list)

    @property
    def promotable(self) -> bool:
        return all(c.passed for c in self.criteria)


def _latest_shadow(connection: duckdb.DuckDBPyConnection) -> str:
    row = connection.execute(
        "SELECT shadow_policy_version FROM decisions WHERE shadow_policy_version IS NOT NULL "
        "ORDER BY audit_sequence DESC LIMIT 1"
    ).fetchone()
    if row is None:
        msg = "no decision with a shadow policy in the lake (export it first: lake export)"
        raise ValueError(msg)
    return str(row[0])


def build_report(
    connection: duckdb.DuckDBPyConnection,
    criteria: ShadowCriteria,
    shadow_version: str | None = None,
) -> ShadowReport:
    """Aggregate the decisions of ``shadow_version`` (default: the latest one shadowed)."""
    version = shadow_version or _latest_shadow(connection)
    select = (
        "SELECT *, coalesce(shadow_outcome = 'manual_review' AND outcome <> 'manual_review', "
        "false) AS added_review FROM decisions WHERE "
    )
    # A view cannot take a parameter: an empty temp table, then a parameterized insert.
    connection.execute(f"CREATE OR REPLACE TEMP TABLE shadowed AS {select} false")
    connection.execute(f"INSERT INTO shadowed {select} shadow_policy_version = ?", [version])
    head = connection.execute(
        "SELECT count(*), min(decided_at), max(decided_at), "
        "quantile_cont(latency_ms, 0.5), quantile_cont(latency_ms, 0.95), max(latency_ms), "
        "count(*) FILTER (WHERE shadow_error IS NOT NULL), "
        "count(*) FILTER (WHERE shadow_sim_check_status = 'skipped_in_shadow'), "
        "count(*) FILTER (WHERE added_review) "
        "FROM shadowed"
    ).fetchone()
    if head is None or not head[0]:
        msg = f"no decision shadowed by {version!r} in the lake"
        raise ValueError(msg)
    total, start, end, p50, p95, latency_max, errors, sim_skipped, added = head
    days = max((end - start).total_seconds() / 86400, 0.0)

    active_versions = [
        str(r[0])
        for r in connection.execute(
            "SELECT DISTINCT policy_version FROM shadowed ORDER BY 1"
        ).fetchall()
    ]
    kinds = dict.fromkeys(_KINDS, 0)
    for kind, count in connection.execute(
        "SELECT shadow_divergence_kind, count(*) FROM shadowed "
        "WHERE shadow_divergence_kind IS NOT NULL GROUP BY 1"
    ).fetchall():
        kinds[str(kind)] = int(count)

    by_use_case = []
    for use_case, decisions, added_uc, active_cost, shadow_cost in connection.execute(
        "SELECT use_case, count(*), count(*) FILTER (WHERE added_review), "
        "coalesce(sum(estimated_factor_cost_brl) FILTER (WHERE shadow_error IS NULL), 0), "
        "coalesce(sum(shadow_estimated_factor_cost_brl) FILTER (WHERE shadow_error IS NULL), 0) "
        "FROM shadowed GROUP BY 1 ORDER BY 1"
    ).fetchall():
        line_kinds = dict.fromkeys(_KINDS, 0)
        for kind, count in connection.execute(
            "SELECT shadow_divergence_kind, count(*) FROM shadowed "
            "WHERE use_case = ? AND shadow_divergence_kind IS NOT NULL GROUP BY 1",
            [use_case],
        ).fetchall():
            line_kinds[str(kind)] = int(count)
        by_use_case.append(
            UseCaseLine(
                use_case=str(use_case),
                decisions=int(decisions),
                kinds=line_kinds,
                added_reviews=int(added_uc),
                active_factor_cost_brl=Decimal(active_cost),
                shadow_factor_cost_brl=Decimal(shadow_cost),
            )
        )

    error_types = {
        str(e): int(c)
        for e, c in connection.execute(
            "SELECT shadow_error, count(*) FROM shadowed WHERE shadow_error IS NOT NULL "
            "GROUP BY 1 ORDER BY 2 DESC, 1"
        ).fetchall()
    }
    reasons = {
        str(r): int(c)
        for r, c in connection.execute(
            "SELECT coalesce(shadow_pix_limit_reason, "
            "list_last(shadow_reason_codes), 'UNKNOWN'), count(*) "
            "FROM shadowed WHERE added_review GROUP BY 1 ORDER BY 2 DESC, 1"
        ).fetchall()
    }
    peak = connection.execute(
        "SELECT coalesce(max(n), 0) FROM (SELECT count(*) AS n FROM shadowed "
        "WHERE added_review GROUP BY CAST(decided_at AS DATE))"
    ).fetchone()
    examples = [
        str(r[0])
        for r in connection.execute(
            "SELECT event_id FROM shadowed WHERE shadow_divergence_kind = 'more_permissive' "
            "ORDER BY audit_sequence LIMIT ?",
            [MAX_EXAMPLES],
        ).fetchall()
    ]

    replaced = kinds[DivergenceKind.REVIEW_TO_FACE.value]
    replaced_by_reason = {
        reason: int(count)
        for reason in sorted(REVIEW_TO_FACE_REASONS)
        for (count,) in connection.execute(
            "SELECT count(*) FROM shadowed WHERE shadow_divergence_kind = 'review_to_face' "
            "AND list_contains(shadow_reason_codes, ?)",
            [reason],
        ).fetchall()
        if count
    }
    face_examples = [
        str(r[0])
        for r in connection.execute(
            "SELECT event_id FROM shadowed WHERE shadow_divergence_kind = 'review_to_face' "
            "ORDER BY audit_sequence LIMIT ?",
            [MAX_EXAMPLES],
        ).fetchall()
    ]
    span = Decimal(str(max(days, 1.0)))
    per_day = (Decimal(int(added)) / span).quantize(Decimal("0.1"))
    error_rate = (Decimal(int(errors)) / Decimal(int(total))).quantize(Decimal("0.0001"))
    report = ShadowReport(
        shadow_version=version,
        active_versions=active_versions,
        start=start,
        end=end,
        days=round(days, 2),
        decisions=int(total),
        by_use_case=by_use_case,
        kinds=kinds,
        errors=error_types,
        error_rate=error_rate,
        added_reviews=int(added),
        added_reviews_by_reason=reasons,
        added_reviews_per_day=per_day,
        added_reviews_peak_day=int(peak[0]) if peak else 0,
        sim_skipped=int(sim_skipped),
        active_factor_cost_brl=sum((u.active_factor_cost_brl for u in by_use_case), Decimal(0)),
        shadow_factor_cost_brl=sum((u.shadow_factor_cost_brl for u in by_use_case), Decimal(0)),
        latency_p50_ms=float(p50),
        latency_p95_ms=float(p95),
        latency_max_ms=int(latency_max),
        more_permissive_examples=examples,
        criteria=[],
        replaced_reviews=replaced,
        replaced_reviews_per_day=(Decimal(replaced) / span).quantize(Decimal("0.1")),
        replaced_reviews_by_reason=replaced_by_reason,
        review_to_face_examples=face_examples,
    )
    return report.model_copy(update={"criteria": evaluate_criteria(report, criteria)})


def evaluate_criteria(report: ShadowReport, criteria: ShadowCriteria) -> list[CriterionResult]:
    """The promotion criteria approved by the product owner (ADR-0029)."""
    permissive = report.kinds.get(DivergenceKind.MORE_PERMISSIVE.value, 0)
    return [
        CriterionResult(
            name="days_in_shadow",
            passed=report.days >= criteria.min_days,
            detail=f"{report.days:.1f} days (minimum {criteria.min_days:g})",
        ),
        CriterionResult(
            name="review_capacity",
            passed=report.added_reviews_per_day <= criteria.review_capacity_per_day,
            detail=(
                f"{report.added_reviews_per_day} added reviews/day, peak "
                f"{report.added_reviews_peak_day} (capacity {criteria.review_capacity_per_day})"
            ),
        ),
        CriterionResult(
            name="p95_latency",
            passed=report.latency_p95_ms < criteria.max_p95_latency_ms,
            detail=f"p95 {report.latency_p95_ms:.0f} ms (under {criteria.max_p95_latency_ms})",
        ),
        CriterionResult(
            name="no_more_permissive",
            passed=permissive == 0,
            detail=(
                f"{permissive} decisions more permissive than the active policy "
                f"({report.replaced_reviews} reviews replaced by face apart, ADR-0031)"
            ),
        ),
        CriterionResult(
            name="shadow_error_rate",
            passed=report.error_rate < criteria.max_error_rate,
            detail=f"{report.error_rate:.2%} failed (under {criteria.max_error_rate:.0%})",
        ),
    ]


def _pct(part: int, whole: int) -> str:
    return f"{part / whole:.1%}" if whole else "-"


def render_markdown(report: ShadowReport) -> str:
    verdict = (
        "**Meets every criterion.** Promotion still needs a person: "
        f"`policies activate {report.shadow_version} --approved-by <name>`."
        if report.promotable
        else "**Not ready to promote**: see the failed criteria."
    )
    lines = [
        f"# Shadow report: {report.shadow_version} (SYNTHETIC data)",
        "",
        f"- Active policy: {', '.join(report.active_versions)}",
        f"- Window (UTC): {report.start.isoformat()} .. {report.end.isoformat()} "
        f"({report.days:.1f} days)",
        f"- Decisions: {report.decisions}",
        f"- {verdict}",
        "",
        "## Promotion criteria",
        "",
        "| Criterion | Result | Detail |",
        "|---|---|---|",
        *(f"| {c.name} | {'pass' if c.passed else 'FAIL'} | {c.detail} |" for c in report.criteria),
        "",
        "## Divergence by use case",
        "",
        "| Use case | Decisions | " + " | ".join(_KINDS) + " | Added reviews |",
        "|---|---:|" + "---:|" * len(_KINDS) + "---:|",
    ]
    for u in report.by_use_case:
        cells = " | ".join(f"{u.kinds[k]} ({_pct(u.kinds[k], u.decisions)})" for k in _KINDS)
        lines.append(f"| {u.use_case} | {u.decisions} | {cells} | {u.added_reviews} |")
    totals = " | ".join(
        f"{report.kinds[k]} ({_pct(report.kinds[k], report.decisions)})" for k in _KINDS
    )
    lines.append(f"| **all** | {report.decisions} | {totals} | {report.added_reviews} |")
    lines += [
        "",
        "## Manual review the shadow would add",
        "",
        f"- {report.added_reviews} decisions ({report.added_reviews_per_day}/day, peak "
        f"{report.added_reviews_peak_day} in a day)",
        *(f"- {reason}: {count}" for reason, count in report.added_reviews_by_reason.items()),
        "",
        "## Manual reviews the shadow would replace with face (ADR-0031)",
        "",
        f"- {report.replaced_reviews} decisions ({report.replaced_reviews_per_day}/day); a failed "
        "challenge still ends in manual review",
        *(f"- {reason}: {count}" for reason, count in report.replaced_reviews_by_reason.items()),
        "",
        "## Cost and latency",
        "",
        f"- Estimated factor cost (decisions the shadow answered): active "
        f"R$ {report.active_factor_cost_brl:.4f}, shadow R$ {report.shadow_factor_cost_brl:.4f} "
        f"(delta R$ {report.shadow_factor_cost_brl - report.active_factor_cost_brl:+.4f})",
        f"- Decision latency with the shadow running: p50 {report.latency_p50_ms:.0f} ms, "
        f"p95 {report.latency_p95_ms:.0f} ms, max {report.latency_max_ms} ms",
        f"- SIM check skipped in shadow (carrier not asked, SIM assumed unchanged): "
        f"{report.sim_skipped}",
        "",
        "## Shadow errors",
        "",
        f"- Rate: {report.error_rate:.2%}",
        *(f"- {name}: {count}" for name, count in report.errors.items()),
    ]
    if report.review_to_face_examples:
        lines += ["", "## Reviews replaced by face (first ones, to sample in `/inspect`)", ""]
        lines += [f"- {event_id}" for event_id in report.review_to_face_examples]
    if report.more_permissive_examples:
        lines += ["", "## More permissive decisions (first ones, see `/inspect`)", ""]
        lines += [f"- {event_id}" for event_id in report.more_permissive_examples]
    return "\n".join(lines) + "\n"
