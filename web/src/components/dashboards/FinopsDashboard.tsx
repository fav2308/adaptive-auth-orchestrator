import Link from "next/link";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL, formatNumber } from "@/lib/format";
import type { FinopsOverview, OpsShowback, ShowbackReport } from "@/lib/types";

import { BudgetBar } from "../BudgetBar";
import { Icon } from "../Icon";
import { DayBars, formatShare, OutcomeBar } from "./charts";
import { Kpi } from "./Kpi";

export const TOP_CENTERS = 5;

/** Cost centers with a budget, most consumed first; then the rest by spend. */
export function closestToBudget(
  centers: ShowbackReport[],
  limit = TOP_CENTERS,
): ShowbackReport[] {
  const spending = centers.filter((c) => Number(c.spent_brl) > 0);
  return [...spending]
    .sort(
      (a, b) =>
        Number(b.consumed_pct ?? -1) - Number(a.consumed_pct ?? -1) ||
        Number(b.spent_brl) - Number(a.spent_brl),
    )
    .slice(0, limit);
}

/** FinOps' overview: the month against the budget, its pace, and the North Star. */
export function FinopsDashboard({
  overview,
  showback,
  t,
  locale,
}: {
  overview: FinopsOverview;
  showback: OpsShowback | null;
  t: Messages;
  locale: Locale;
}) {
  const f = t.dashboard.finops;
  const { burn, north_star: star, decisions } = overview;
  const budgeted = Number(overview.budget_brl) > 0;
  const pace = budgeted ? Number(overview.budget_brl) / burn.days_in_month : 0;
  const centers = showback ? closestToBudget(showback.cost_centers) : [];
  return (
    <div className="dashboard" data-tour="overview">
      <dl className="kpis">
        <Kpi
          label={f.northStar.title}
          tone="accent"
          note={
            Number(star.spent_brl) === 0
              ? f.northStar.none
              : star.cost_per_secured_brl === null
                ? f.northStar.noSecured
                : format(f.northStar.note, {
                    secured: formatNumber(star.secured, locale),
                    cost: formatBRL(star.cost_per_secured_brl, locale, 4),
                  })
          }
        >
          {star.secured_per_brl === null
            ? "—"
            : formatNumber(star.secured_per_brl, locale, 2)}
        </Kpi>
        <Kpi
          label={f.spent}
          note={
            budgeted && overview.consumed_pct !== null
              ? format(f.spentNote, {
                  pct: formatNumber(overview.consumed_pct, locale, 1),
                  budget: formatBRL(overview.budget_brl, locale),
                })
              : f.noBudget
          }
        >
          {formatBRL(overview.spent_brl, locale)}
        </Kpi>
        <Kpi
          label={f.perDay}
          note={format(f.perDayNote, {
            days: burn.days_elapsed,
            total: burn.days_in_month,
          })}
        >
          {formatBRL(burn.per_day_brl, locale)}
        </Kpi>
        <Kpi
          label={`${f.projected} (${t.dashboard.estimate})`}
          tone={burn.projected_over_budget ? "danger" : undefined}
          note={
            burn.projected_pct === null
              ? f.noBudget
              : burn.projected_over_budget
                ? `${f.projectedOver} · ${format(f.projectedNote, { pct: formatNumber(burn.projected_pct, locale, 1) })}`
                : format(f.projectedNote, {
                    pct: formatNumber(burn.projected_pct, locale, 1),
                  })
          }
        >
          {formatBRL(burn.projected_brl, locale)}
        </Kpi>
        <Kpi
          label={f.frictionless}
          note={format(f.frictionlessNote, {
            count: formatNumber(decisions.by_outcome.allow, locale),
            total: formatNumber(decisions.total, locale),
          })}
        >
          {overview.frictionless_rate === null
            ? "—"
            : `${formatShare(overview.frictionless_rate, locale)}%`}
        </Kpi>
      </dl>
      <p className="muted dashboard__help">{f.northStar.help}</p>

      <div className="dashboard__grid">
        <section className="panel" aria-labelledby="dash-spend">
          <h2 id="dash-spend">{f.chart}</h2>
          <DayBars
            title={f.chart}
            points={overview.days.map((d) => ({
              day: d.day,
              value: Number(d.spent_brl),
              label: formatBRL(d.spent_brl, locale, 4),
            }))}
            reference={
              budgeted
                ? {
                    value: pace,
                    label: format(f.pace, {
                      amount: formatBRL(pace.toFixed(4), locale),
                    }),
                  }
                : undefined
            }
            locale={locale}
            t={t}
            captionHidden
          />
          <OutcomeBar
            mix={decisions}
            title={f.decisions}
            t={t}
            locale={locale}
          />
        </section>

        <section className="panel" aria-labelledby="dash-centers">
          <div className="dashboard__head">
            <h2 id="dash-centers">{f.centers.title}</h2>
            <Link className="button button--ghost" href="/showback">
              {f.centers.open}
              <Icon name="arrowRight" size={14} />
            </Link>
          </div>
          {centers.length === 0 ? (
            <p className="muted">{f.centers.empty}</p>
          ) : (
            <ul className="center-list">
              {centers.map((c) => (
                <li key={c.cost_center}>
                  <p className="center-list__name">
                    <span className="mono">{c.cost_center}</span>
                    <span className="muted">{c.business_unit}</span>
                    <span className="center-list__spent">
                      {formatBRL(c.spent_brl, locale)}
                    </span>
                  </p>
                  <BudgetBar report={c} t={t} locale={locale} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
