import Link from "next/link";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { deadlineOf } from "@/lib/deadline";
import { formatNumber } from "@/lib/format";
import type { CaseSummary } from "@/lib/types";

import { shortId } from "./ReviewQueue";

/** The case after `current` in queue order, or the first other case; null when none is left. */
export function nextCaseId(cases: CaseSummary[], current: string): string | null {
  const index = cases.findIndex((c) => c.event_id === current);
  const after = index < 0 ? cases : [...cases.slice(index + 1), ...cases.slice(0, index)];
  return after.find((c) => c.event_id !== current)?.event_id ?? null;
}

interface Props {
  cases: CaseSummary[];
  current: string;
  now: Date;
  t: Messages;
  locale: Locale;
}

/** The queue beside the open case, in the API's order (most urgent first). */
export function CaseRail({ cases, current, now, t, locale }: Props) {
  const r = t.case.rail;
  return (
    <nav className="rail" aria-label={r.label}>
      <p className="rail__head">{format(r.count, { count: cases.length })}</p>
      <ul>
        {cases.map((item) => {
          const deadline = deadlineOf(item.review_deadline, item.deadline_passed, now, locale, t);
          const isCurrent = item.event_id === current;
          return (
            <li key={item.event_id}>
              <Link
                href={`/reviews/${item.event_id}`}
                className={`rail__item rail__item--${deadline.state}`}
                aria-current={isCurrent ? "page" : undefined}
                data-row-link
              >
                <span className="rail__id">
                  <code>{shortId(item.event_id)}</code>
                  <span className="rail__score">{formatNumber(item.score, locale)}</span>
                </span>
                <span className="rail__meta">
                  {item.use_case} · {deadline.text}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
