import { format, type Locale, type Messages } from "@/i18n/messages";
import { barWidth, budgetStatus, OVER_PCT, WARNING_PCT } from "@/lib/budget";
import { formatBRL, formatNumber } from "@/lib/format";
import { absMoney, isNegative } from "@/lib/money";
import type { ShowbackReport } from "@/lib/types";

/** Consumed share of a cost center's monthly budget, with the 80% and 100% marks. */
export function BudgetBar({
  report,
  t,
  locale,
}: {
  report: ShowbackReport;
  t: Messages;
  locale: Locale;
}) {
  const status = budgetStatus(report.consumed_pct);
  const statusText = t.showback.budget.status[status];
  if (report.budget_brl === null || report.consumed_pct === null) {
    return (
      <p className="budget budget--none" data-status="none">
        {t.showback.budget.noBudget}
      </p>
    );
  }
  const consumed = format(t.showback.budget.consumed, {
    pct: formatNumber(report.consumed_pct, locale, 2),
    budget: formatBRL(report.budget_brl, locale),
  });
  const remaining = report.remaining_brl ?? "0";
  const balance = isNegative(remaining)
    ? format(t.showback.budget.exceeded, { amount: formatBRL(absMoney(remaining), locale) })
    : format(t.showback.budget.remaining, { amount: formatBRL(remaining, locale) });
  return (
    <div className={`budget budget--${status}`} data-status={status}>
      <div
        className="budget__track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={barWidth(report.consumed_pct)}
        aria-valuetext={`${consumed}. ${statusText}`}
        aria-label={t.showback.budget.title}
      >
        <span className="budget__fill" style={{ width: `${barWidth(report.consumed_pct)}%` }} />
        <span className="budget__mark" style={{ left: `${WARNING_PCT}%` }} aria-hidden="true" />
        <span className="budget__mark" style={{ left: `${OVER_PCT}%` }} aria-hidden="true" />
      </div>
      <p className="budget__text">
        <strong>{statusText}</strong> · {consumed} · {balance}
      </p>
    </div>
  );
}
