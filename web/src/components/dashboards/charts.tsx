import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatNumber } from "@/lib/format";
import type { Outcome, OutcomeMix } from "@/lib/types";

/**
 * Outcomes in a fixed order, so each keeps its color whatever the counts (never by rank). The
 * order is the palette's validated slot order (blue, orange, aqua, yellow): neighbours in the
 * stacked bar stay apart for color-blind readers, and deny gets the warm hue.
 */
export const OUTCOMES: readonly Outcome[] = [
  "allow",
  "deny",
  "step_up",
  "manual_review",
];

/** "18/12" or "12/18": a Brasília calendar day (`YYYY-MM-DD`) in the reader's language. */
export function formatDay(day: string, locale: Locale): string {
  return new Intl.DateTimeFormat(locale, {
    day: "2-digit",
    month: "2-digit",
    timeZone: "UTC",
  }).format(new Date(`${day}T12:00:00Z`));
}

/** A share 0–1 (decimal string or number) as a percent with up to one decimal. */
export function formatShare(share: string | number, locale: Locale): string {
  return formatNumber(Math.round(Number(share) * 1000) / 10, locale, 1);
}

export interface BarPoint {
  day: string;
  value: number;
  /** The value as read: "R$ 4,30", "3 vereditos". */
  label: string;
}

/** Height of each bar in percent of the tallest (or of `reference`, if taller). */
export function barHeights(values: number[], reference = 0): number[] {
  const top = Math.max(reference, ...values, 0);
  return values.map((v) => (top > 0 ? (v / top) * 100 : 0));
}

/**
 * Whether a reference line fits the bars' scale. A line far above every bar (a budget pace many
 * times the spend) would flatten them, so it is then only named in the legend.
 */
export const REFERENCE_SCALE = 2;
export function referenceFits(values: number[], reference: number): boolean {
  const top = Math.max(...values, 0);
  return top > 0 && reference <= top * REFERENCE_SCALE;
}

/**
 * One bar per day, thin and anchored to the baseline, with an optional reference line (the
 * budget's daily pace). Each bar has a tooltip; the same numbers are in a table below.
 */
export function DayBars({
  title,
  points,
  locale,
  t,
  reference,
  captionHidden = false,
}: {
  title: string;
  points: BarPoint[];
  locale: Locale;
  t: Messages;
  reference?: { value: number; label: string };
  /** The panel's heading already names the chart: keep the caption for screen readers only. */
  captionHidden?: boolean;
}) {
  const values = points.map((p) => p.value);
  const fits =
    reference !== undefined && referenceFits(values, reference.value);
  const scale = fits ? reference.value : 0;
  const heights = barHeights(values, scale);
  const top = Math.max(scale, ...values, 0);
  const line = fits && top > 0 ? (reference.value / top) * 100 : null;
  const empty = values.every((v) => v === 0);
  return (
    <figure className="daybars">
      <figcaption className={captionHidden ? "sr-only" : "daybars__title"}>
        {title}
      </figcaption>
      {empty && (
        <p className="daybars__empty muted">{t.dashboard.emptyPeriod}</p>
      )}
      <div className="daybars__plot" aria-hidden="true" hidden={empty}>
        {line !== null && (
          <span
            className="daybars__ref"
            style={{ bottom: `${line}%` }}
            title={reference!.label}
          />
        )}
        <ol className="daybars__bars">
          {points.map((p, i) => (
            <li
              key={p.day}
              className="daybars__col"
              title={`${formatDay(p.day, locale)} · ${p.label}`}
            >
              <span
                className="daybars__bar"
                style={{ height: `${heights[i]}%` }}
              />
            </li>
          ))}
        </ol>
      </div>
      <div className="daybars__axis" aria-hidden="true">
        <span>{points.length ? formatDay(points[0]!.day, locale) : ""}</span>
        {reference && (
          <span
            className={
              fits ? "daybars__legend" : "daybars__legend daybars__legend--off"
            }
          >
            {reference.label}
          </span>
        )}
        <span>
          {points.length > 1
            ? formatDay(points[points.length - 1]!.day, locale)
            : ""}
        </span>
      </div>
      <details className="daybars__table">
        <summary>{t.dashboard.table}</summary>
        <table className="table table--compact">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr>
              <th scope="col">{t.dashboard.day}</th>
              <th scope="col" className="num">
                {title}
              </th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.day}>
                <td>{formatDay(p.day, locale)}</td>
                <td className="num">{p.label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

/** Decision outcomes as one stacked bar with a legend that carries the numbers. */
export function OutcomeBar({
  mix,
  title,
  t,
  locale,
}: {
  mix: OutcomeMix;
  title: string;
  t: Messages;
  locale: Locale;
}) {
  const present = OUTCOMES.filter((o) => mix.by_outcome[o] > 0);
  return (
    <figure className="mix">
      <figcaption className="daybars__title">{title}</figcaption>
      {mix.total === 0 ? (
        <p className="muted">{t.dashboard.mix.empty}</p>
      ) : (
        <>
          <div
            className="mix__bar"
            role="img"
            aria-label={t.dashboard.mix.label}
          >
            {present.map((o) => (
              <span
                key={o}
                className={`mix__seg mix__seg--${o}`}
                style={{ flexGrow: mix.by_outcome[o] }}
                title={`${t.case.outcome[o]} · ${mix.by_outcome[o]}`}
              />
            ))}
          </div>
          <ul className="mix__legend">
            {OUTCOMES.map((o) => (
              <li key={o} data-outcome={o}>
                <span
                  className={`mix__swatch mix__seg--${o}`}
                  aria-hidden="true"
                />
                <span>{t.case.outcome[o]}</span>
                <span className="mix__value">
                  {format(t.dashboard.mix.share, {
                    count: formatNumber(mix.by_outcome[o], locale),
                    pct: formatShare(mix.by_outcome[o] / mix.total, locale),
                  })}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </figure>
  );
}

export interface StackSeries<K extends string> {
  key: K;
  label: string;
  /** CSS class that paints the series: one of the palette's fixed slots. */
  className: string;
}

export interface StackDay<K extends string> {
  day: string;
  total: number;
  totalLabel: string;
  values: Record<K, number>;
  labels: Record<K, string>;
}

/**
 * One stacked bar per day: each series keeps its slot whatever its size, with a legend and
 * a table carrying the numbers (identity never by color alone).
 */
export function StackedDayBars<K extends string>({
  title,
  series,
  days,
  totalHeading,
  locale,
  t,
}: {
  title: string;
  series: StackSeries<K>[];
  days: StackDay<K>[];
  totalHeading: string;
  locale: Locale;
  t: Messages;
}) {
  const heights = barHeights(days.map((d) => d.total));
  const empty = days.every((d) => d.total === 0);
  return (
    <figure className="daybars">
      <figcaption className="sr-only">{title}</figcaption>
      <ul className="mix__legend mix__legend--inline">
        {series.map((s) => (
          <li key={s.key}>
            <span className={`mix__swatch ${s.className}`} aria-hidden="true" />
            <span>{s.label}</span>
          </li>
        ))}
      </ul>
      {empty && (
        <p className="daybars__empty muted">{t.dashboard.emptyPeriod}</p>
      )}
      <div className="daybars__plot" aria-hidden="true" hidden={empty}>
        <ol className="daybars__bars">
          {days.map((d, i) => (
            <li
              key={d.day}
              className="daybars__col"
              title={[
                `${formatDay(d.day, locale)} · ${d.totalLabel}`,
                ...series.map((s) => `${s.label}: ${d.labels[s.key]}`),
              ].join("\n")}
            >
              <span
                className="daybars__stack"
                style={{ height: `${heights[i]}%` }}
              >
                {series
                  .filter((s) => d.values[s.key] > 0)
                  .map((s) => (
                    <span
                      key={s.key}
                      className={`daybars__part ${s.className}`}
                      style={{ flexGrow: d.values[s.key] }}
                    />
                  ))}
              </span>
            </li>
          ))}
        </ol>
      </div>
      <div className="daybars__axis" aria-hidden="true">
        <span>{days.length ? formatDay(days[0]!.day, locale) : ""}</span>
        <span>
          {days.length > 1 ? formatDay(days[days.length - 1]!.day, locale) : ""}
        </span>
      </div>
      <details className="daybars__table">
        <summary>{t.dashboard.table}</summary>
        <table className="table table--compact">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr>
              <th scope="col">{t.dashboard.day}</th>
              {series.map((s) => (
                <th scope="col" key={s.key} className="num">
                  {s.label}
                </th>
              ))}
              <th scope="col" className="num">
                {totalHeading}
              </th>
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.day}>
                <td>{formatDay(d.day, locale)}</td>
                {series.map((s) => (
                  <td key={s.key} className="num">
                    {d.labels[s.key]}
                  </td>
                ))}
                <td className="num">{d.totalLabel}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

/** A tiny bar trend, decorative: its numbers are said next to it in text. */
export function Sparkline({
  values,
  label,
}: {
  values: number[];
  label: string;
}) {
  const heights = barHeights(values);
  return (
    <span className="sparkline" role="img" aria-label={label}>
      {heights.map((h, i) => (
        <span
          key={i}
          className="sparkline__bar"
          style={{ height: `${Math.max(h, values[i]! > 0 ? 6 : 0)}%` }}
        />
      ))}
    </span>
  );
}
