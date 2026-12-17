import Link from "next/link";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { deadlineOf } from "@/lib/deadline";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { CaseSummary } from "@/lib/types";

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

/** Cases waiting for an analyst, in the order the API gives (live deadlines first). */
export function ReviewQueue({ cases, now, recorded, t, locale }: Props) {
  return (
    <>
      <h1>{t.reviews.title}</h1>
      <p className="muted">{t.reviews.intro}</p>
      {recorded && (
        <p className={recorded.late ? "notice notice--warning" : "notice notice--ok"} role="status">
          {format(recorded.late ? t.reviews.recordedLate : t.reviews.recorded, {
            event: shortId(recorded.eventId),
          })}
        </p>
      )}
      {cases.length === 0 ? (
        <p className="empty">{t.reviews.empty}</p>
      ) : (
        <div className="table-wrap" data-tour="queue">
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
                  <tr key={item.event_id}>
                    <td>
                      <Link
                        href={`/reviews/${item.event_id}`}
                        aria-label={`${t.reviews.open} ${shortId(item.event_id)}`}
                      >
                        <code>{shortId(item.event_id)}</code>
                      </Link>
                    </td>
                    <td>
                      <span className={`deadline deadline--${deadline.state}`}>{deadline.text}</span>
                    </td>
                    <td>{formatDateTime(item.decided_at, locale)}</td>
                    <td>{item.consumer_id}</td>
                    <td>{item.use_case}</td>
                    <td className="num">{formatNumber(item.score, locale)}</td>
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
        </div>
      )}
    </>
  );
}
