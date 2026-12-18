import Link from "next/link";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { deadlineOf } from "@/lib/deadline";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { CaseSummary } from "@/lib/types";

import { Icon } from "../Icon";
import { TableWrap } from "../TableWrap";

interface Props {
  cases: CaseSummary[];
  now: Date;
  recorded: { eventId: string; late: boolean } | null;
  t: Messages;
  locale: Locale;
}

export function shortId(eventId: string): string {
  return eventId.slice(0, 8);
}

/** The verdict just recorded, said on the page the analyst lands on next. */
export function RecordedNotice({
  recorded,
  t,
}: {
  recorded: { eventId: string; late: boolean };
  t: Messages;
}) {
  return (
    <p className={recorded.late ? "notice notice--warning" : "notice notice--ok"} role="status">
      {format(recorded.late ? t.reviews.recordedLate : t.reviews.recorded, {
        event: shortId(recorded.eventId),
      })}
    </p>
  );
}

/** Cases waiting for an analyst, in the order the API gives (live deadlines first). */
export function ReviewQueue({ cases, now, recorded, t, locale }: Props) {
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{t.reviews.title}</h1>
          <p className="muted">{t.reviews.intro}</p>
        </div>
      </header>
      <QueueStats cases={cases} now={now} t={t} locale={locale} />
      {recorded && <RecordedNotice recorded={recorded} t={t} />}
      {cases.length === 0 ? (
        <p className="empty">{t.reviews.empty}</p>
      ) : (
        <TableWrap label={t.reviews.title} tour="queue">
          <table className="table" aria-labelledby="queue-title">
            <caption id="queue-title" className="sr-only">
              {t.reviews.title}
            </caption>
            <thead>
              <tr>
                <th scope="col">{t.reviews.columns.event}</th>
                <th scope="col" data-tour="deadline">
                  {t.reviews.columns.deadline}
                </th>
                <th scope="col">{t.reviews.columns.decidedAt}</th>
                <th scope="col">{t.reviews.columns.consumer}</th>
                <th scope="col">{t.reviews.columns.useCase}</th>
                <th scope="col" className="num">
                  {t.reviews.columns.score}
                </th>
                <th scope="col">{t.reviews.columns.reasons}</th>
                <th scope="col">{t.reviews.columns.opinion}</th>
              </tr>
            </thead>
            <tbody>
              {cases.map((item) => {
                const deadline = deadlineOf(
                  item.review_deadline,
                  item.deadline_passed,
                  now,
                  locale,
                  t,
                );
                return (
                  <tr key={item.event_id} className={`row row--${deadline.state}`}>
                    <td>
                      <Link
                        data-row-link
                        href={`/reviews/${item.event_id}`}
                        aria-label={`${t.reviews.open} ${shortId(item.event_id)}`}
                      >
                        <code>{shortId(item.event_id)}</code>
                      </Link>
                    </td>
                    <td>
                      <span className={`deadline deadline--${deadline.state}`}>
                        {deadline.state !== "none" && <Icon name="clock" size={13} />}
                        {deadline.text}
                      </span>
                    </td>
                    <td>{formatDateTime(item.decided_at, locale)}</td>
                    <td>{item.consumer_id}</td>
                    <td>{item.use_case}</td>
                    <td className="num">
                      <span className="score">{formatNumber(item.score, locale)}</span>
                    </td>
                    <td>
                      <ul className="codes">
                        {item.reason_codes.map((code) => (
                          <li key={code}>
                            <code>{code}</code>
                          </li>
                        ))}
                      </ul>
                    </td>
                    <td>
                      {item.opinion ? (
                        <span className={`verdict-tag verdict-tag--${item.opinion.recommendation}`}>
                          {t.verdict.options[item.opinion.recommendation]} ·{" "}
                          {t.opinion.level[item.opinion.confidence]}
                        </span>
                      ) : (
                        <span className="muted">{t.reviews.noOpinion}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableWrap>
      )}
    </>
  );
}

/** Counts of the queue as the analyst sees it: how many, how many against the clock. */
function QueueStats({
  cases,
  now,
  t,
  locale,
}: {
  cases: CaseSummary[];
  now: Date;
  t: Messages;
  locale: Locale;
}) {
  const states = cases.map(
    (item) => deadlineOf(item.review_deadline, item.deadline_passed, now, locale, t).state,
  );
  const stats = [
    { id: "total", value: cases.length, tone: "neutral" },
    { id: "due", value: states.filter((state) => state === "due").length, tone: "warning" },
    { id: "passed", value: states.filter((state) => state === "passed").length, tone: "danger" },
    {
      id: "withOpinion",
      value: cases.filter((item) => item.opinion !== null).length,
      tone: "ai",
    },
  ] as const;
  return (
    <dl className="kpis" aria-label={t.reviews.stats.label}>
      {stats.map((stat) => (
        <div key={stat.id} className={`kpi kpi--${stat.tone}`}>
          <dt>{t.reviews.stats[stat.id]}</dt>
          <dd>{formatNumber(stat.value, locale)}</dd>
        </div>
      ))}
    </dl>
  );
}
