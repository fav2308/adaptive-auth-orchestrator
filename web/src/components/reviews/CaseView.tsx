import Link from "next/link";
import type { ReactNode } from "react";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { reasonText } from "@/i18n/reason-codes";
import { deadlineOf } from "@/lib/deadline";
import { formatBRL, formatDateTime, formatNumber, formatRelative } from "@/lib/format";
import type { CaseDetail, CaseOpinion } from "@/lib/types";

import { OpinionButton } from "./OpinionButton";
import { shortId } from "./ReviewQueue";
import { VerdictForm } from "./VerdictForm";

interface Props {
  detail: CaseDetail;
  operatorId: string;
  now: Date;
  /** Fresh idempotency keys, made on the server for each form. */
  keys: { opinion: string; verdict: string };
  t: Messages;
  locale: Locale;
}

/** One case: facts, reasons, the agent's suggestion and the analyst's verdict form. */
export function CaseView({ detail, operatorId, now, keys, t, locale }: Props) {
  const { case: item, facts, explanation } = detail;
  const deadline = deadlineOf(item.review_deadline, item.deadline_passed, now, locale, t);
  return (
    <>
      <p>
        <Link href="/reviews">← {t.reviews.back}</Link>
      </p>
      <h1>{format(t.case.title, { event: shortId(item.event_id) })}</h1>
      {deadline.state === "passed" && (
        <p className="notice notice--danger" role="alert" data-tour="case-deadline">
          {t.case.passedWarning}
        </p>
      )}
      {deadline.state === "due" && item.review_deadline && (
        <p className="notice notice--warning" data-tour="case-deadline">
          {format(t.case.dueWarning, {
            at: formatDateTime(item.review_deadline, locale),
            relative: formatRelative(item.review_deadline, now, locale),
          })}
        </p>
      )}
      <div className="case-grid">
        <div>
          <Facts detail={detail} t={t} locale={locale} />
          <section aria-labelledby="reasons-title" data-tour="reasons">
            <h2 id="reasons-title">{t.case.reasons.title}</h2>
            <dl className="reasons">
              {facts.reason_codes.map((code) => (
                <div key={code}>
                  <dt>
                    <code>{code}</code>
                  </dt>
                  <dd>{reasonText(code, locale, facts.glossary)}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section aria-labelledby="signals-title">
            <h2 id="signals-title">{t.case.signals.title}</h2>
            <Signals label={t.case.signals.device} value={facts.device} t={t} />
            <Signals label={t.case.signals.bureau} value={facts.bureau} t={t} />
          </section>
          <section aria-labelledby="explanation-title">
            <h2 id="explanation-title">{t.case.explanation.title}</h2>
            {explanation ? (
              <>
                <p>{explanation.summary}</p>
                <ul>
                  {explanation.factors.map((factor) => (
                    <li key={factor.reason_code}>{factor.text}</li>
                  ))}
                </ul>
                <p>{explanation.next_step}</p>
              </>
            ) : (
              <p className="muted">{t.case.explanation.none}</p>
            )}
          </section>
        </div>
        <div>
          <section className="panel" aria-labelledby="opinion-title" data-tour="opinion">
            <h2 id="opinion-title">{t.opinion.title}</h2>
            <p className="muted">{t.opinion.disclaimer}</p>
            {item.opinion ? (
              <Opinion opinion={item.opinion} t={t} />
            ) : (
              <>
                <p>{t.opinion.none}</p>
                <OpinionButton eventId={item.event_id} idempotencyKey={keys.opinion} t={t} />
              </>
            )}
          </section>
          <section className="panel" aria-labelledby="verdict-title" data-tour="verdict">
            <h2 id="verdict-title">{t.verdict.title}</h2>
            <VerdictForm
              eventId={item.event_id}
              idempotencyKey={keys.verdict}
              operatorId={operatorId}
              recommendation={item.opinion?.recommendation ?? null}
              t={t}
            />
          </section>
        </div>
      </div>
    </>
  );
}

function Facts({ detail, t, locale }: { detail: CaseDetail; t: Messages; locale: Locale }) {
  const { case: item, facts } = detail;
  const f = t.case.facts;
  const outcome = t.case.outcome[facts.outcome as keyof typeof t.case.outcome] ?? facts.outcome;
  const assurance =
    t.case.assurance[facts.required_assurance as keyof typeof t.case.assurance] ??
    facts.required_assurance;
  const rows: [string, ReactNode][] = [
    [f.outcome, outcome],
    [f.score, formatNumber(facts.score, locale)],
    [f.confidence, formatNumber(facts.confidence, locale, 2)],
    [f.decidedAt, formatDateTime(facts.decided_at, locale)],
    [f.consumer, item.consumer_id],
    [f.useCase, facts.use_case],
    [f.channel, facts.channel],
    [f.value, facts.value_brl === null ? f.none : formatBRL(facts.value_brl, locale)],
    [f.assurance, assurance],
    [f.factor, facts.selected_factor ?? f.none],
    [f.degraded, facts.degraded ? f.yes : f.no],
    [f.policy, <code key="p">{facts.policy_version}</code>],
    [f.scorer, <code key="s">{facts.scorer_version}</code>],
  ];
  return (
    <section aria-labelledby="facts-title" data-tour="facts">
      <h2 id="facts-title">{f.title}</h2>
      <dl className="facts">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Signals({
  label,
  value,
  t,
}: {
  label: string;
  value: Record<string, unknown> | null;
  t: Messages;
}) {
  return (
    <details className="signals">
      <summary>{label}</summary>
      {value === null ? (
        <p className="muted">{t.case.signals.unavailable}</p>
      ) : (
        <pre>{JSON.stringify(value, null, 2)}</pre>
      )}
    </details>
  );
}

function Opinion({ opinion, t }: { opinion: CaseOpinion; t: Messages }) {
  return (
    <>
      <dl className="facts">
        <div>
          <dt>{t.opinion.recommendation}</dt>
          <dd>
            <span className={`verdict-tag verdict-tag--${opinion.recommendation}`}>
              {t.verdict.options[opinion.recommendation]}
            </span>
          </dd>
        </div>
        <div>
          <dt>{t.opinion.confidence}</dt>
          <dd>{t.opinion.level[opinion.confidence]}</dd>
        </div>
      </dl>
      <h3>{t.opinion.rationale}</h3>
      <p>{opinion.rationale}</p>
      <h3>{t.opinion.evidence}</h3>
      <ul>
        {opinion.evidence.map((item, index) => (
          <li key={index}>
            <span className="badge">{t.opinion.source[item.source]}</span> {item.fact}
          </li>
        ))}
      </ul>
    </>
  );
}
