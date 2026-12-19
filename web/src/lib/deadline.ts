import { format, type Locale, type Messages } from "@/i18n/messages";

import { formatRelative } from "./format";

export type DeadlineState = "none" | "due" | "passed";

/**
 * A case's review deadline as the analyst reads it. Only held Pix have one (ADR-0034); the
 * API says whether it has passed, so the page and the API agree even if clocks drift.
 */
export function deadlineOf(
  deadline: string | null,
  passed: boolean,
  now: Date,
  locale: Locale,
  t: Messages,
): { state: DeadlineState; text: string } {
  if (deadline === null) return { state: "none", text: t.reviews.deadline.none };
  const relative = formatRelative(deadline, now, locale);
  if (passed) return { state: "passed", text: format(t.reviews.deadline.passed, { relative }) };
  return { state: "due", text: format(t.reviews.deadline.dueIn, { relative }) };
}
