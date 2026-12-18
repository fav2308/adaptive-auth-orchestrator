import Link from "next/link";

import { BudgetBar } from "@/components/BudgetBar";
import { CostExplorer } from "@/components/costs/CostExplorer";
import { Icon } from "@/components/Icon";
import { format, type Locale, type Messages } from "@/i18n/messages";
import { formatBRL, formatDateTime, formatNumber } from "@/lib/format";
import { isPositive, sumMoney } from "@/lib/money";
import { formatPeriod, shiftPeriod } from "@/lib/period";
import type {
  AgentCostReport,
  CostCategory,
  CostExplorerReport,
  Money,
  OpsShowback,
  ShowbackLine,
  ShowbackReport,
} from "@/lib/types";
import { TableWrap } from "./TableWrap";

const CATEGORIES: CostCategory[] = ["factor", "enrichment", "llm"];
/** Business unit the API uses for spend whose cost center has no active consumer any more. */
const UNREGISTERED = "unregistered";

interface Props {
  data: OpsShowback;
  llm: AgentCostReport;
  /** The cost explorer of the same month (ADR-0047); `null` if it did not answer. */
  costs?: CostExplorerReport | null;
  currentPeriod: string;
  t: Messages;
  locale: Locale;
}

/** The FinOps screen: month picker, totals, cost explorer, matrix, budgets with detail, LLM cost
 * by agent. */
export function ShowbackView({ data, llm, costs, currentPeriod, t, locale }: Props) {
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{t.showback.title}</h1>
          <p className="muted">{t.showback.intro}</p>
        </div>
        <PeriodNav period={data.period} currentPeriod={currentPeriod} t={t} locale={locale} />
      </header>
      <Totals data={data} t={t} locale={locale} />
      {costs === null ? (
        <p className="notice notice--info">{t.costs.unavailable}</p>
      ) : costs ? (
        <CostExplorer report={costs} t={t} locale={locale} />
      ) : null}
      {data.cost_centers.length === 0 ? (
        <p className="panel">{t.showback.empty}</p>
      ) : (
        <>
          <CategoryMatrix centers={data.cost_centers} t={t} locale={locale} />
          <section id="budgets" data-tour="budgets">
            <h2 className="section-title">{t.showback.budget.title}</h2>
            <ul className="centers">
              {data.cost_centers.map((center, index) => (
                <CostCenterCard
                  key={center.cost_center}
                  report={center}
                  first={index === 0}
                  t={t}
                  locale={locale}
                />
              ))}
            </ul>
          </section>
        </>
      )}
      <LlmCosts report={llm} t={t} locale={locale} />
    </>
  );
}

function PeriodNav({
  period,
  currentPeriod,
  t,
  locale,
}: {
  period: string;
  currentPeriod: string;
  t: Messages;
  locale: Locale;
}) {
  const next = shiftPeriod(period, 1);
  return (
    <div className="period" data-tour="period">
      <Link
        className="button button--ghost"
        href={`/showback?period=${shiftPeriod(period, -1)}`}
        data-hotkey="["
        aria-keyshortcuts="["
      >
        <Icon name="arrowLeft" size={14} />
        <span className="sr-only">{t.showback.period.previous}</span>
      </Link>
      <span className="period__label" aria-label={t.showback.period.label}>
        {formatPeriod(period, locale)}
      </span>
      {next <= currentPeriod ? (
        <Link
          className="button button--ghost"
          href={`/showback?period=${next}`}
          data-hotkey="]"
          aria-keyshortcuts="]"
        >
          <Icon name="arrowRight" size={14} />
          <span className="sr-only">{t.showback.period.next}</span>
        </Link>
      ) : (
        <span className="button button--ghost button--disabled" aria-disabled="true">
          <Icon name="arrowRight" size={14} />
          <span className="sr-only">{t.showback.period.next}</span>
        </span>
      )}
      {period !== currentPeriod && (
        <Link className="button button--ghost" href="/showback">
          {t.showback.period.current}
        </Link>
      )}
      <a
        className="button"
        href={`/showback/export?period=${period}`}
        download
        data-tour="export"
      >
        <Icon name="download" size={14} />
        {t.showback.exportCsv}
      </a>
    </div>
  );
}

function Totals({ data, t, locale }: { data: OpsShowback; t: Messages; locale: Locale }) {
  return (
    <dl className="kpis" data-tour="totals">
      <div className="kpi kpi--accent">
        <dt>{t.showback.totals.spent}</dt>
        <dd>{formatBRL(data.spent_brl, locale)}</dd>
      </div>
      <div className="kpi">
        <dt>{t.showback.totals.budget}</dt>
        <dd>{formatBRL(data.budget_brl, locale)}</dd>
      </div>
      <div className="kpi">
        <dt>{t.showback.totals.centers}</dt>
        <dd>{formatNumber(data.cost_centers.length, locale)}</dd>
      </div>
    </dl>
  );
}

function byCategory(lines: ShowbackLine[]): Record<CostCategory, Money> {
  const of = (category: CostCategory) =>
    sumMoney(lines.filter((line) => line.category === category).map((line) => line.total_brl));
  return { factor: of("factor"), enrichment: of("enrichment"), llm: of("llm") };
}

function CategoryMatrix({
  centers,
  t,
  locale,
}: {
  centers: ShowbackReport[];
  t: Messages;
  locale: Locale;
}) {
  return (
    <section data-tour="matrix">
      <h2 className="section-title" id="matrix-title">
        {t.showback.matrix.title}
      </h2>
      <TableWrap label={t.showback.matrix.title}>
        <table className="table" aria-labelledby="matrix-title">
          <thead>
            <tr>
              <th scope="col">{t.showback.matrix.costCenter}</th>
              {CATEGORIES.map((category) => (
                <th scope="col" key={category} className="num">
                  {t.showback.category[category]}
                </th>
              ))}
              <th scope="col" className="num">
                {t.showback.matrix.total}
              </th>
            </tr>
          </thead>
          <tbody>
            {centers.map((center) => {
              const sums = byCategory(center.lines);
              return (
                <tr key={center.cost_center}>
                  <th scope="row">{center.cost_center}</th>
                  {CATEGORIES.map((category) => (
                    <td key={category} className="num">
                      {formatBRL(sums[category], locale)}
                    </td>
                  ))}
                  <td className="num">
                    <strong>{formatBRL(center.spent_brl, locale)}</strong>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableWrap>
    </section>
  );
}

function CostCenterCard({
  report,
  first,
  t,
  locale,
}: {
  report: ShowbackReport;
  /** The first card's lines are the tour's example. */
  first: boolean;
  t: Messages;
  locale: Locale;
}) {
  const unit =
    report.business_unit === UNREGISTERED ? t.showback.budget.unregistered : report.business_unit;
  return (
    <li className="card center" id={`cc-${report.cost_center}`} data-cost-center={report.cost_center}>
      <div className="center__head">
        <h3>{report.cost_center}</h3>
        <span className="muted">{unit}</span>
        <span className="center__spent">{formatBRL(report.spent_brl, locale)}</span>
      </div>
      <BudgetBar report={report} t={t} locale={locale} />
      {report.alerts.length > 0 && (
        <ul className="alerts">
          {[...report.alerts]
            .sort((a, b) => a.threshold_pct - b.threshold_pct)
            .map((alert) => (
              <li key={alert.alert_id} className={`alert alert--${alert.threshold_pct}`}>
                {format(t.showback.budget.alert, {
                  threshold: alert.threshold_pct,
                  at: formatDateTime(alert.raised_at, locale),
                })}
              </li>
            ))}
        </ul>
      )}
      <details data-tour={first ? "lines" : undefined}>
        <summary>{format(t.showback.lines.summary, { count: report.lines.length })}</summary>
        {report.lines.length === 0 ? (
          <p className="muted">{t.showback.lines.empty}</p>
        ) : (
          <LinesTable lines={report.lines} t={t} locale={locale} />
        )}
      </details>
    </li>
  );
}

function LinesTable({ lines, t, locale }: { lines: ShowbackLine[]; t: Messages; locale: Locale }) {
  const useCases = t.showback.useCase as Record<string, string>;
  return (
    <TableWrap label={format(t.showback.lines.summary, { count: lines.length })}>
      <table className="table table--compact">
        <thead>
          <tr>
            <th scope="col">{t.showback.lines.consumer}</th>
            <th scope="col">{t.showback.lines.useCase}</th>
            <th scope="col">{t.showback.lines.category}</th>
            <th scope="col">{t.showback.lines.item}</th>
            <th scope="col">{t.showback.lines.provider}</th>
            <th scope="col">{t.showback.lines.priceVersion}</th>
            <th scope="col" className="num">
              {t.showback.lines.events}
            </th>
            <th scope="col" className="num">
              {t.showback.lines.total}
            </th>
            <th scope="col" className="num">
              {t.showback.lines.overBudget}
            </th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr
              key={`${line.consumer_id}|${line.use_case}|${line.item}|${line.provider}|${line.price_version}`}
            >
              <td>{line.consumer_id}</td>
              <td>{useCases[line.use_case] ?? line.use_case}</td>
              <td>{t.showback.category[line.category]}</td>
              <td>
                <code>{line.item}</code>
              </td>
              <td>{line.provider}</td>
              <td>
                <code>{line.price_version}</code>
              </td>
              <td className="num">{formatNumber(line.events, locale)}</td>
              <td className="num">{formatBRL(line.total_brl, locale, 4)}</td>
              <td className="num">
                {isPositive(line.over_budget_brl) ? formatBRL(line.over_budget_brl, locale, 4) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  );
}

function LlmCosts({ report, t, locale }: { report: AgentCostReport; t: Messages; locale: Locale }) {
  return (
    <section id="llm" data-tour="llm">
      <h2 className="section-title" id="llm-title">
        {t.llm.title}
      </h2>
      {report.by_agent.length === 0 ? (
        <p className="panel muted">{t.llm.empty}</p>
      ) : (
        <>
          <p className="muted">{format(t.llm.note, { runs: report.runs })}</p>
          <TableWrap label={t.llm.title}>
            <table className="table" aria-labelledby="llm-title">
              <thead>
                <tr>
                  <th scope="col">{t.llm.agent}</th>
                  <th scope="col" className="num">
                    {t.llm.runs}
                  </th>
                  <th scope="col" className="num">
                    {t.llm.completed}
                  </th>
                  <th scope="col" className="num">
                    {t.llm.calls}
                  </th>
                  <th scope="col" className="num">
                    {t.llm.tokensIn}
                  </th>
                  <th scope="col" className="num">
                    {t.llm.tokensOut}
                  </th>
                  <th scope="col" className="num">
                    {t.llm.cost}
                  </th>
                </tr>
              </thead>
              <tbody>
                {report.by_agent.map((row) => (
                  <tr key={row.agent}>
                    <th scope="row">
                      <code>{row.agent}</code>
                    </th>
                    <td className="num">{formatNumber(row.runs, locale)}</td>
                    <td className="num">{formatNumber(row.completed, locale)}</td>
                    <td className="num">{formatNumber(row.llm_calls, locale)}</td>
                    <td className="num">{formatNumber(row.input_tokens, locale)}</td>
                    <td className="num">{formatNumber(row.output_tokens, locale)}</td>
                    <td className="num">{formatBRL(row.cost_brl, locale, 4)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">{t.llm.total}</th>
                  <td colSpan={5} />
                  <td className="num">
                    <strong>{formatBRL(report.total_brl, locale, 4)}</strong>
                  </td>
                </tr>
              </tfoot>
            </table>
          </TableWrap>
        </>
      )}
    </section>
  );
}
