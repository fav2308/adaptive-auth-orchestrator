import Link from "next/link";
import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatNumber, formatRelative } from "@/lib/format";
import type { AnalystOverview, CaseSummary } from "@/lib/types";

import { Icon } from "../Icon";
import { shortId } from "../reviews/ReviewQueue";
import { DayBars, formatShare, OutcomeBar } from "./charts";
import { Kpi } from "./Kpi";

export const NEXT_CASES = 5;

/** The analyst's overview: the queue now, the window's verdicts and the next cases. */
export function AnalystDashboard({
  overview,
  queue,
  now,
  t,
  locale,
}: {
  overview: AnalystOverview;
  /** `null` when the queue could not be read: the list is left out, not shown empty. */
  queue: CaseSummary[] | null;
  now: Date;
  t: Messages;
  locale: Locale;
}) {
  const a = t.dashboard.analyst;
  const { queue: health, verdicts } = overview;
  const days = { days: overview.window_days };
  return (
    <div className="dashboard" data-tour="overview">
      <section className="dashboard__section" aria-labelledby="dash-queue">
        <div className="dashboard__head">
          <h2 id="dash-queue">{a.queue.title}</h2>
          <Link className="button button--ghost" href="/reviews">
            {a.queue.open}
            <Icon name="arrowRight" size={14} />
          </Link>
        </div>
        <dl className="kpis">
          <Kpi label={a.queue.pending} tone="accent">
            {formatNumber(health.pending, locale)}
            {health.truncated && "+"}
          </Kpi>
          <Kpi
            label={a.queue.urgent}
            tone={health.urgent ? "warning" : undefined}
          >
            {formatNumber(health.urgent, locale)}
          </Kpi>
          <Kpi
            label={a.queue.passed}
            tone={health.passed_deadline ? "danger" : undefined}
          >
            {formatNumber(health.passed_deadline, locale)}
          </Kpi>
          <Kpi label={a.queue.oldest}>
            {health.oldest_decided_at
              ? formatRelative(health.oldest_decided_at, now, locale)
              : a.queue.none}
          </Kpi>
        </dl>
        {health.truncated && (
          <p className="notice notice--info">
            {format(a.queue.truncated, {
              count: formatNumber(health.pending, locale),
            })}
          </p>
        )}
      </section>

      <div className="dashboard__grid">
        <section className="panel" aria-labelledby="dash-verdicts">
          <h2 id="dash-verdicts">{format(a.verdicts.title, days)}</h2>
          <dl className="kpis kpis--compact">
            <Kpi label={a.verdicts.count}>
              {formatNumber(verdicts.verdicts, locale)}
            </Kpi>
            <Kpi
              label={a.verdicts.agreement}
              tone="ai"
              note={
                verdicts.agreement_rate === null
                  ? a.verdicts.noOpinion
                  : format(a.verdicts.agreementNote, {
                      agreed: formatNumber(verdicts.agreed, locale),
                      total: formatNumber(verdicts.with_opinion, locale),
                    })
              }
            >
              {verdicts.agreement_rate === null
                ? a.queue.none
                : `${formatShare(verdicts.agreement_rate, locale)}%`}
            </Kpi>
            <Kpi
              label={a.verdicts.late}
              tone={verdicts.late ? "warning" : undefined}
            >
              {formatNumber(verdicts.late, locale)}
            </Kpi>
          </dl>
          <DayBars
            title={a.verdicts.chart}
            points={verdicts.days.map((d) => ({
              day: d.day,
              value: d.verdicts,
              label: format(a.verdicts.perDay, {
                count: formatNumber(d.verdicts, locale),
              }),
            }))}
            locale={locale}
            t={t}
          />
        </section>

        <section className="panel" aria-labelledby="dash-next">
          <h2 id="dash-next">{a.next.title}</h2>
          {queue === null ? null : queue.length === 0 ? (
            <p className="muted">{a.next.empty}</p>
          ) : (
            <ol className="next-cases">
              {queue.slice(0, NEXT_CASES).map((c) => (
                <li
                  key={c.event_id}
                  className={c.deadline_passed ? "next-cases--late" : undefined}
                >
                  <Link href={`/reviews/${c.event_id}`} className="mono">
                    {shortId(c.event_id)}
                  </Link>
                  <span>
                    {c.consumer_id} · {c.use_case}
                  </span>
                  <span className="muted">
                    {c.review_deadline
                      ? format(a.next.deadline, {
                          when: formatRelative(c.review_deadline, now, locale),
                        })
                      : a.next.noDeadline}
                  </span>
                </li>
              ))}
            </ol>
          )}
          <OutcomeBar
            mix={overview.decisions}
            title={format(a.decisions, days)}
            t={t}
            locale={locale}
          />
        </section>
      </div>
    </div>
  );
}
