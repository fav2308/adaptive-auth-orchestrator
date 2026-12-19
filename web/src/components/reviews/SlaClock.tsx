"use client";

import { useEffect, useState } from "react";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatDateTime, formatRelative } from "@/lib/format";

import { Icon } from "../Icon";

/** Under this, the clock turns red and says so once to screen readers. */
export const URGENT_MS = 5 * 60_000;

export type SlaState = "due" | "urgent" | "passed";

/**
 * Where a held Pix's deadline stands. The API's `passed` wins: once it says the deadline has
 * passed, the clock never shows time left, even if this browser's clock is behind.
 */
export function slaState(deadline: string, now: number, passed: boolean): SlaState {
  const left = Date.parse(deadline) - now;
  if (passed || left <= 0) return "passed";
  return left <= URGENT_MS ? "urgent" : "due";
}

/** "4:05", "1:02:09": time left or overdue, to the second. */
export function clockText(ms: number): string {
  const total = Math.floor(Math.abs(ms) / 1000);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = String(total % 60).padStart(2, "0");
  if (hours > 0) return `${hours}:${String(minutes).padStart(2, "0")}:${seconds}`;
  return `${minutes}:${seconds}`;
}

interface Props {
  deadline: string;
  passed: boolean;
  /** The server's time when the page was made, so the first paint matches the server's. */
  now: string;
  t: Messages;
  locale: Locale;
}

/** A held Pix's deadline as a live countdown, with what happens when it runs out. */
export function SlaClock({ deadline, passed, now, t, locale }: Props) {
  const [at, setAt] = useState(() => Date.parse(now));
  useEffect(() => {
    const timer = window.setInterval(() => setAt(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const state = slaState(deadline, at, passed);
  const left = Date.parse(deadline) - at;
  const s = t.case.sla;
  return (
    <section className={`sla sla--${state}`} aria-label={s.label} data-tour="case-deadline">
      <div className="sla__clock">
        <Icon name="clock" />
        <span className="sla__label">{state === "passed" ? s.over : s.left}</span>
        <strong className="sla__time" role="timer" aria-live="off">
          {clockText(state === "passed" ? Math.min(left, 0) : left)}
        </strong>
      </div>
      <p className="sla__note" role={state === "passed" ? "alert" : undefined}>
        {state === "passed"
          ? t.case.passedWarning
          : format(t.case.dueWarning, {
              at: formatDateTime(deadline, locale),
              relative: formatRelative(deadline, new Date(at), locale),
            })}
      </p>
      {/* Said once when the clock turns urgent, not every second; "passed" is the alert above. */}
      <p className="sr-only" role="status">
        {state === "urgent" ? s.urgent : ""}
      </p>
    </section>
  );
}
