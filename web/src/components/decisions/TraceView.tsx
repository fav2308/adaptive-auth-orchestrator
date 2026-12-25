import Link from "next/link";

import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL, formatDateTime, formatMs, formatNumber } from "@/lib/format";
import type { CostItem, DecisionTrace, TraceStage, TraceStep } from "@/lib/types";

import { Icon } from "../Icon";
import { shortId } from "../reviews/ReviewQueue";
import { AppSignalsPanel, DemoNote } from "./AppSignalsPanel";
import { DemoBadge } from "./DemoBadge";

interface Props {
  trace: DecisionTrace;
  t: Messages;
  locale: Locale;
}

/** One bar of the timeline: where it starts and how long it takes, in milliseconds. */
export interface Bar {
  id: string;
  label: string;
  start: number;
  length: number;
  /** A provider inside a stage: drawn lighter and indented. */
  nested: boolean;
  status: string;
}

/**
 * The timeline (ADR-0045): stages one after another, providers in parallel from the start of
 * enrichment. A decision recorded before stage times shows its providers alone.
 */
export function timelineBars(trace: DecisionTrace, stageLabel: (s: TraceStage) => string): Bar[] {
  const bars: Bar[] = [];
  let start = 0;
  for (const stage of trace.stages) {
    if (stage.latency_ms !== null) {
      bars.push({
        id: stage.stage,
        label: stageLabel(stage),
        start,
        length: stage.latency_ms,
        nested: false,
        status: "ok",
      });
    }
    if (stage.stage === "enrichment") {
      for (const step of stage.steps) {
        if (step.latency_ms === null) continue;
        bars.push({
          id: `provider-${step.name}`,
          label: step.name,
          start,
          length: step.latency_ms,
          nested: true,
          status: step.status,
        });
      }
    }
    start += stage.latency_ms ?? 0;
  }
  return bars;
}

/** The decision as a timeline and stage by stage, with what each step cost. */
export function TraceView({ trace, t, locale }: Props) {
  const tr = t.trace;
  const stageLabel = (s: TraceStage) => tr.stages[s.stage];
  const bars = timelineBars(trace, stageLabel);
  const legacy = trace.measured_ms === null;
  const outcome = t.case.outcome[trace.outcome as keyof typeof t.case.outcome] ?? trace.outcome;
  const demo = trace.app_signals?.source === "scenario" || trace.app_scenario !== null;
  const scenario = trace.app_signals?.scenario ?? trace.app_scenario;
  return (
    <>
      <header className="page-head">
        <div>
          <Link className="back-link" href="/decisions">
            <Icon name="arrowLeft" size={14} />
            {tr.back}
          </Link>
          <h1>{format(tr.title, { event: shortId(trace.event_id) })}</h1>
          <ul className="chips">
            {demo && (
              <li>
                <DemoBadge scenario={scenario} t={t} />
              </li>
            )}
            <li>
              <span className="chip__label">{t.case.facts.outcome}</span>{" "}
              <strong className={`outcome outcome--${trace.outcome}`}>{outcome}</strong>
            </li>
            <li>
              <span className="chip__label">{t.case.facts.score}</span>{" "}
              <strong>{formatNumber(trace.score, locale)}</strong>
            </li>
            <li>
              <span className="chip__label">{t.case.facts.useCase}</span> {trace.use_case} ·{" "}
              {trace.channel}
            </li>
            {trace.value_brl !== null && (
              <li>
                <span className="chip__label">{t.case.facts.value}</span>{" "}
                <strong>{formatBRL(trace.value_brl, locale)}</strong>
              </li>
            )}
            <li>
              <span className="chip__label">{t.case.facts.consumer}</span> {trace.consumer_id} ·{" "}
              {trace.cost_center}
            </li>
            <li>
              <span className="chip__label">{t.case.facts.decidedAt}</span>{" "}
              {formatDateTime(trace.decided_at, locale)}
            </li>
          </ul>
        </div>
      </header>
      {demo && <DemoNote scenario={scenario} t={t} />}

      <dl className="kpis" aria-label={tr.kpis.label} data-tour="trace-kpis">
        <Kpi label={tr.kpis.latency}>
          {trace.latency_ms === null ? tr.kpis.notMeasured : formatMs(trace.latency_ms, locale)}
        </Kpi>
        <Kpi label={tr.kpis.measured}>
          {trace.measured_ms === null ? tr.kpis.notMeasured : formatMs(trace.measured_ms, locale)}
        </Kpi>
        <Kpi label={tr.kpis.cost}>{formatBRL(trace.cost_brl, locale, 4)}</Kpi>
        <Kpi label={tr.kpis.factor} note={tr.estimateNote}>
          {formatBRL(trace.estimated_factor_cost_brl, locale, 4)}
        </Kpi>
      </dl>

      <section className="panel" aria-labelledby="timeline-title" data-tour="timeline">
        <h2 id="timeline-title">{tr.timeline.title}</h2>
        <p className="muted">{legacy ? tr.timeline.legacy : tr.timeline.intro}</p>
        <Timeline bars={bars} total={trace.latency_ms} t={t} locale={locale} />
      </section>

      {trace.app_signals && <AppSignalsPanel app={trace.app_signals} t={t} locale={locale} />}

      {trace.stages.map((stage) => (
        <Stage key={stage.stage} stage={stage} t={t} locale={locale} />
      ))}

      {trace.other_costs.length > 0 && (
        <section className="panel" aria-labelledby="other-costs-title">
          <h2 id="other-costs-title">{tr.otherCosts}</h2>
          <Costs costs={trace.other_costs} t={t} locale={locale} />
        </section>
      )}
    </>
  );
}

function Kpi({ label, note, children }: { label: string; note?: string; children: string }) {
  return (
    <div className="kpi">
      <dt>{label}</dt>
      <dd>{children}</dd>
      {note && <dd className="kpi__note muted">{note}</dd>}
    </div>
  );
}

function Timeline({
  bars,
  total,
  t,
  locale,
}: {
  bars: Bar[];
  total: number | null;
  t: Messages;
  locale: Locale;
}) {
  const end = Math.max(total ?? 0, ...bars.map((b) => b.start + b.length), 1);
  const pct = (ms: number) => `${(ms / end) * 100}%`;
  return (
    <ol className="timeline" aria-label={t.trace.timeline.label}>
      {bars.map((bar) => {
        const status = t.trace.status[bar.status as keyof typeof t.trace.status] ?? bar.status;
        const late = bar.status !== "ok";
        return (
          <li
            key={bar.id}
            className={`timeline__row${bar.nested ? " timeline__row--nested" : ""}`}
            title={`${bar.label}: ${formatMs(bar.length, locale)}`}
          >
            <span className="timeline__label">{bar.label}</span>
            <span className="timeline__track" aria-hidden="true">
              <span
                className={`timeline__bar${late ? " timeline__bar--late" : ""}`}
                style={{ left: pct(bar.start), width: `max(2px, ${pct(bar.length)})` }}
              />
            </span>
            <span className="timeline__value">
              {formatMs(bar.length, locale)}
              {late && <span className="tag tag--warning">{status}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function Stage({ stage, t, locale }: { stage: TraceStage; t: Messages; locale: Locale }) {
  const tr = t.trace;
  const id = `stage-${stage.stage}`;
  return (
    <section className="panel stage" aria-labelledby={id}>
      <div className="stage__head">
        <h2 id={id}>{tr.stages[stage.stage]}</h2>
        <span className="stage__meta">
          {stage.latency_ms !== null && <span>{formatMs(stage.latency_ms, locale)}</span>}
          {Number(stage.cost_brl) > 0 && <span>{formatBRL(stage.cost_brl, locale, 4)}</span>}
        </span>
      </div>
      <p className="muted">{tr.stageHint[stage.stage]}</p>
      <ol className="steps">
        {stage.steps.map((step, index) => (
          <Step key={`${step.name}-${index}`} stage={stage} step={step} t={t} locale={locale} />
        ))}
      </ol>
    </section>
  );
}

function Step({
  stage,
  step,
  t,
  locale,
}: {
  stage: TraceStage;
  step: TraceStep;
  t: Messages;
  locale: Locale;
}) {
  const tr = t.trace;
  const name =
    stage.stage === "rules" ? (tr.rules[step.name as keyof typeof tr.rules] ?? step.name) : step.name;
  const status =
    tr.status[step.status as keyof typeof tr.status] ??
    t.case.outcome[step.status as keyof typeof t.case.outcome] ??
    step.status;
  const facts = Object.entries(step.facts).filter(([, value]) => value !== null);
  return (
    <li className="step">
      <div className="step__head">
        <strong>{name}</strong>
        <span className={`tag step__status step__status--${step.status}`}>{status}</span>
        <span className="step__meta">
          {step.latency_ms !== null && <span>{formatMs(step.latency_ms, locale)}</span>}
          {Number(step.cost_brl) > 0 && <span>{formatBRL(step.cost_brl, locale, 4)}</span>}
        </span>
      </div>
      {step.reason_codes.length > 0 && (
        <ul className="codes" aria-label={tr.step.codes}>
          {step.reason_codes.map((code) => (
            <li key={code}>
              <code>{code}</code>
            </li>
          ))}
        </ul>
      )}
      {facts.length > 0 && (
        <dl className="step__facts" aria-label={tr.step.facts}>
          {facts.map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{typeof value === "object" ? JSON.stringify(value) : String(value)}</dd>
            </div>
          ))}
        </dl>
      )}
      {step.costs.length > 0 && <Costs costs={step.costs} t={t} locale={locale} />}
    </li>
  );
}

function Costs({ costs, t, locale }: { costs: CostItem[]; t: Messages; locale: Locale }) {
  const s = t.trace.step;
  return (
    <table className="table table--compact">
      <caption className="sr-only">{s.costs}</caption>
      <thead>
        <tr>
          <th scope="col">{s.item}</th>
          <th scope="col">{s.provider}</th>
          <th scope="col">{s.priceVersion}</th>
          <th scope="col" className="num">
            {s.cost}
          </th>
        </tr>
      </thead>
      <tbody>
        {costs.map((cost, index) => (
          <tr key={`${cost.item}-${index}`}>
            <td>{cost.item}</td>
            <td>{cost.provider}</td>
            <td>
              <code>{cost.price_version}</code>
            </td>
            <td className="num">{formatBRL(cost.cost_brl, locale, 4)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
