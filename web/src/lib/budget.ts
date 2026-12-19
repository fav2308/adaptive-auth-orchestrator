/** Budget alert thresholds of the platform (ADR-0012): 80% warns, 100% is over budget. */
export const WARNING_PCT = 80;
export const OVER_PCT = 100;

export type BudgetStatus = "none" | "ok" | "warning" | "over";

/** Status of a cost center from the API's `consumed_pct` (a decimal string, or `null`). */
export function budgetStatus(consumedPct: string | null): BudgetStatus {
  if (consumedPct === null) return "none";
  const pct = Number(consumedPct);
  if (pct >= OVER_PCT) return "over";
  if (pct >= WARNING_PCT) return "warning";
  return "ok";
}

/** Width of the bar, 0–100 (the text shows the real value, also above 100%). */
export function barWidth(consumedPct: string | null): number {
  if (consumedPct === null) return 0;
  return Math.min(Math.max(Number(consumedPct), 0), 100);
}
