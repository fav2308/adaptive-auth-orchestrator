import Link from "next/link";
import type { ReactNode } from "react";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL, formatDateTime, formatNumber } from "@/lib/format";
import type { Recorded } from "@/lib/recorded";
import type {
  CaseDetail,
  CaseHistory,
  CaseOpinion,
  CaseSummary,
} from "@/lib/types";

import { DemoNote } from "../decisions/AppSignalsPanel";
import { DemoBadge } from "../decisions/DemoBadge";
import { Icon } from "../Icon";

import { CaseRail, nextCaseId } from "./CaseRail";
import { CustomerHistory } from "./CustomerHistory";
import { OpinionButton } from "./OpinionButton";
import { RecordedNotice, shortId } from "./ReviewQueue";
import { ScorePanel } from "./ScorePanel";
import { SlaClock } from "./SlaClock";
import { VerdictForm } from "./VerdictForm";

interface Props {
  detail: CaseDetail;
  /** The customer's earlier decisions; null when the API could not answer. */
  history: CaseHistory | null;
  /** The queue for the side rail and "next case"; null when the API could not answer. */
  queue: CaseSummary[] | null;
  /** A verdict just recorded on the previous case, when the analyst came here as "next". */
  recorded: Recorded | null;
  operatorId: string;
  now: Date;
  /** Fresh idempotency keys, made on the server for each form. */
  keys: { opinion: string; verdict: string };
  t: Messages;
  locale: Locale;
}

/**
 * The case desk (ADR-0044): the queue on the side, the held Pix's clock, why the score is what
 * it is, what the customer did before, the agent's suggestion and the analyst's verdict.
 */
export function CaseView({
  detail,
  history,
  queue,
  recorded,
  operatorId,
  now,
  keys,
  t,
  locale,
}: Props) {
  const { case: item, facts, explanation } = detail;
  const others = queue ?? [];
  const next = nextCaseId(others, item.event_id);
  const outcome =
    t.case.outcome[facts.outcome as keyof typeof t.case.outcome] ??
    facts.outcome;
  return (
    <div className={others.length > 0 ? "desk" : "desk desk--solo"}>
      {others.length > 0 && (
        <CaseRail
          cases={others}
          current={item.event_id}
          now={now}
          t={t}
          locale={locale}
        />
      )}
      <div className="desk__case case-grid">
        <div className="case-grid__main">
          <header className="page-head">
            <div>
              <Link className="back-link" href="/reviews">
                <Icon name="arrowLeft" size={14} />
                {t.reviews.back}
              </Link>
              <h1>{format(t.case.title, { event: shortId(item.event_id) })}</h1>
              <ul className="chips">
                {facts.app_scenario && (
                  <li>
                    <DemoBadge scenario={facts.app_scenario} t={t} />
                  </li>
                )}
                <li>
                  <span className="chip__label">{t.case.facts.score}</span>{" "}
                  <strong>{formatNumber(facts.score, locale)}</strong>
                </li>
                <li>
                  <span className="chip__label">{t.case.facts.outcome}</span>{" "}
                  {outcome}
                </li>
                <li>
                  <span className="chip__label">{t.case.facts.useCase}</span>{" "}
                  {facts.use_case}
                </li>
                {facts.value_brl !== null && (
                  <li>
                    <span className="chip__label">{t.case.facts.value}</span>{" "}
                    <strong>{formatBRL(facts.value_brl, locale)}</strong>
                  </li>
                )}
                <li>
                  <span className="chip__label">{t.case.facts.consumer}</span>{" "}
                  {item.consumer_id}
                </li>
                {detail.masked_cpf && (
                  <li title={t.case.facts.cpfNote}>
                    <span className="chip__label">{t.case.facts.cpf}</span>{" "}
                    <span className="chip__mono" data-testid="case-cpf">
                      {detail.masked_cpf}
                    </span>
                  </li>
                )}
              </ul>
            </div>
          </header>
          {facts.app_scenario && <DemoNote scenario={facts.app_scenario} t={t} />}
          {recorded && <RecordedNotice recorded={recorded} t={t} />}
          {item.review_deadline && (
            <SlaClock
              deadline={item.review_deadline}
              passed={item.deadline_passed}
              now={now.toISOString()}
              t={t}
              locale={locale}
            />
          )}
          <ScorePanel
            facts={facts}
            breakdown={detail.score_breakdown ?? null}
            t={t}
            locale={locale}
          />
          <CustomerHistory history={history} now={now} t={t} locale={locale} />
          <Facts detail={detail} t={t} locale={locale} />
          <section className="panel" aria-labelledby="signals-title">
            <h2 id="signals-title">{t.case.signals.title}</h2>
            <Signals label={t.case.signals.device} value={facts.device} t={t} />
            <Signals label={t.case.signals.bureau} value={facts.bureau} t={t} />
          </section>
          <section className="panel" aria-labelledby="explanation-title">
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
        <div className="case-grid__side">
          <section
            className="panel panel--ai"
            aria-labelledby="opinion-title"
            data-tour="opinion"
          >
            <h2 id="opinion-title">
              <Icon name="spark" />
              {t.opinion.title}
            </h2>
            <p className="muted">{t.opinion.disclaimer}</p>
            {item.opinion ? (
              <Opinion opinion={item.opinion} t={t} />
            ) : (
              <>
                <p>{t.opinion.none}</p>
                <OpinionButton
                  eventId={item.event_id}
                  idempotencyKey={keys.opinion}
                  t={t}
                />
              </>
            )}
          </section>
          <section
            className="panel panel--verdict"
            aria-labelledby="verdict-title"
            data-tour="verdict"
          >
            <h2 id="verdict-title">{t.verdict.title}</h2>
            <VerdictForm
              eventId={item.event_id}
              idempotencyKey={keys.verdict}
              operatorId={operatorId}
              recommendation={item.opinion?.recommendation ?? null}
              nextEventId={next}
              t={t}
            />
          </section>
        </div>
      </div>
    </div>
  );
}

function Facts({
  detail,
  t,
  locale,
}: {
  detail: CaseDetail;
  t: Messages;
  locale: Locale;
}) {
  const { case: item, facts } = detail;
  const f = t.case.facts;
  const outcome =
    t.case.outcome[facts.outcome as keyof typeof t.case.outcome] ??
    facts.outcome;
  const assurance =
    t.case.assurance[
      facts.required_assurance as keyof typeof t.case.assurance
    ] ?? facts.required_assurance;
  const rows: [string, ReactNode][] = [
    [f.outcome, outcome],
    [f.score, formatNumber(facts.score, locale)],
    [f.confidence, formatNumber(facts.confidence, locale, 2)],
    [f.decidedAt, formatDateTime(facts.decided_at, locale)],
    [f.consumer, item.consumer_id],
    [f.useCase, facts.use_case],
    [f.channel, facts.channel],
    [
      f.value,
      facts.value_brl === null ? f.none : formatBRL(facts.value_brl, locale),
    ],
    [f.assurance, assurance],
    [f.factor, facts.selected_factor ?? f.none],
    [f.degraded, facts.degraded ? f.yes : f.no],
    [f.policy, <code key="p">{facts.policy_version}</code>],
    [f.scorer, <code key="s">{facts.scorer_version}</code>],
  ];
  return (
    <section className="panel" aria-labelledby="facts-title" data-tour="facts">
      <div className="stage__head">
        <h2 id="facts-title">{f.title}</h2>
        <Link href={`/decisions/${item.event_id}`}>{t.trace.caseLink}</Link>
      </div>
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
            <span
              className={`verdict-tag verdict-tag--${opinion.recommendation}`}
            >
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
            <span className="tag">{t.opinion.source[item.source]}</span>{" "}
            {item.fact}
          </li>
        ))}
      </ul>
    </>
  );
}
