/** Shapes of the operator API's JSON (ADR-0039). Money is a decimal string, never a number. */

export type Money = string;

export type CostCategory = "factor" | "enrichment" | "llm";

export interface ShowbackLine {
  consumer_id: string;
  use_case: string;
  category: CostCategory;
  item: string;
  provider: string;
  price_version: string;
  events: number;
  total_brl: Money;
  over_budget_brl: Money;
}

export interface BudgetAlert {
  alert_id: string;
  cost_center: string;
  period: string;
  threshold_pct: number;
  budget_brl: Money;
  spent_brl: Money;
  triggered_by_event_id: string;
  raised_at: string;
}

export interface ShowbackReport {
  period: string;
  cost_center: string;
  business_unit: string;
  budget_brl: Money | null;
  spent_brl: Money;
  over_budget_brl: Money;
  consumed_pct: string | null;
  remaining_brl: Money | null;
  lines: ShowbackLine[];
  alerts: BudgetAlert[];
}

export interface OpsShowback {
  period: string;
  spent_brl: Money;
  budget_brl: Money;
  cost_centers: ShowbackReport[];
}

export interface AgentCostRow {
  agent: string;
  runs: number;
  completed: number;
  llm_calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_brl: Money;
}

export interface AgentCostReport {
  runs: number;
  by_agent: AgentCostRow[];
  by_cost_center: Record<string, Money>;
  total_brl: Money;
}
