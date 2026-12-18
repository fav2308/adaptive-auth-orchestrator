import { format, type Locale, type Messages } from "@/i18n/messages";
import { reasonText } from "@/i18n/reason-codes";
import { formatNumber } from "@/lib/format";
import type { DecisionFacts, ScoreBreakdown } from "@/lib/types";

interface Props {
  facts: DecisionFacts;
  breakdown: ScoreBreakdown | null;
  t: Messages;
  locale: Locale;
}

/** Codes the policy added: they explain the outcome but carry no points. */
export function policyCodes(facts: DecisionFacts, breakdown: ScoreBreakdown | null): string[] {
  if (breakdown === null) return [];
  const scored = new Set(breakdown.contributions.map((c) => c.reason_code));
  return facts.reason_codes.filter((code) => !scored.has(code));
}

/**
 * Why the score is what it is (ADR-0044): each rule's points, replayed by the API from the
 * decision's snapshot, then the policy's own rules. When the API cannot replay the score
 * exactly, the recorded reasons are shown alone: never an approximate explanation.
 */
export function ScorePanel({ facts, breakdown, t, locale }: Props) {
  const s = t.case.score;
  const reason = (code: string) => reasonText(code, locale, facts.glossary);
  return (
    <section className="panel" aria-labelledby="score-title" data-tour="reasons">
      <h2 id="score-title">{format(s.title, { score: formatNumber(facts.score, locale) })}</h2>
      {breakdown === null ? (
        <>
          <p className="muted">{format(s.unavailable, { scorer: facts.scorer_version })}</p>
          <Reasons codes={facts.reason_codes} reason={reason} />
        </>
      ) : (
        <Breakdown facts={facts} breakdown={breakdown} reason={reason} t={t} locale={locale} />
      )}
    </section>
  );
}

function Breakdown({
  facts,
  breakdown,
  reason,
  t,
  locale,
}: {
  facts: DecisionFacts;
  breakdown: ScoreBreakdown;
  reason: (code: string) => string;
  t: Messages;
  locale: Locale;
}) {
  const s = t.case.score;
  const scale = Math.max(breakdown.raw_total, breakdown.cap, 1);
  const policy = policyCodes(facts, breakdown);
  const n = (value: number) => formatNumber(value, locale);
  return (
    <>
      <p className="muted">{format(s.intro, { scorer: breakdown.scorer_version })}</p>
      <div className="scorebar" role="img" aria-label={s.bar}>
        {breakdown.contributions.map((c, index) => (
          <span
            key={c.reason_code}
            className={`scorebar__part scorebar__part--${index % 4}`}
            style={{ width: `${(Math.max(c.points, 0) / scale) * 100}%` }}
            title={`${c.reason_code} ${format(s.points, { points: n(c.points) })}`}
          />
        ))}
        {breakdown.capped && (
          <span
            className="scorebar__cap"
            style={{ left: `${(breakdown.cap / scale) * 100}%` }}
            aria-hidden="true"
          />
        )}
      </div>
      <ol className="contributions">
        {breakdown.contributions.map((c, index) => (
          <li key={c.reason_code}>
            <span className={`swatch scorebar__part--${index % 4}`} aria-hidden="true" />
            <div>
              <code>{c.reason_code}</code>
              <p>{reason(c.reason_code)}</p>
            </div>
            <strong className="contributions__points">
              {format(s.points, { points: n(c.points) })}
            </strong>
          </li>
        ))}
      </ol>
      <p className="muted">
        {format(s.total, { raw: n(breakdown.raw_total), cap: n(breakdown.cap) })}
        {breakdown.capped && <> {format(s.capped, { cap: n(breakdown.cap) })}</>}
      </p>
      {policy.length > 0 && (
        <>
          <h3>{s.policy}</h3>
          <p className="muted">{format(s.policyHint, { policy: facts.policy_version })}</p>
          <Reasons codes={policy} reason={reason} />
        </>
      )}
    </>
  );
}

function Reasons({ codes, reason }: { codes: string[]; reason: (code: string) => string }) {
  return (
    <dl className="reasons">
      {codes.map((code) => (
        <div key={code}>
          <dt>
            <code>{code}</code>
          </dt>
          <dd>{reason(code)}</dd>
        </div>
      ))}
    </dl>
  );
}
