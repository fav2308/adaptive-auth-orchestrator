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

export type Verdict = "legitimate" | "fraud" | "inconclusive";
export type Confidence = "low" | "medium" | "high";

export interface EvidenceItem {
  source: "decision" | "history";
  fact: string;
}

export interface CaseOpinion {
  recommendation: Verdict;
  confidence: Confidence;
  rationale: string;
  evidence: EvidenceItem[];
}

export interface CaseSummary {
  event_id: string;
  decided_at: string;
  consumer_id: string;
  use_case: string;
  score: number;
  reason_codes: string[];
  review_deadline: string | null;
  deadline_passed: boolean;
  opinion: CaseOpinion | null;
}

export interface DecisionFacts {
  decision_audit_id: string;
  event_id: string;
  decided_at: string;
  use_case: string;
  channel: string;
  value_brl: Money | null;
  outcome: string;
  required_assurance: string;
  selected_factor: string | null;
  reason_codes: string[];
  /** What each code means, from the platform's glossary (pt-BR, ADR-0020). */
  glossary: Record<string, string>;
  score: number;
  confidence: number;
  degraded: boolean;
  policy_version: string;
  scorer_version: string;
  device: Record<string, unknown> | null;
  bureau: Record<string, unknown> | null;
  /** Demo scenario id when the event came from the app's demo panel (ADR-0052 §3). */
  app_scenario?: string | null;
}

export interface Explanation {
  summary: string;
  factors: { reason_code: string; text: string }[];
  next_step: string;
}

/** One rule's points in the score, replayed from the decision's snapshot (ADR-0044). */
export interface ScoreContribution {
  reason_code: string;
  points: number;
}

export interface ScoreBreakdown {
  scorer_version: string;
  contributions: ScoreContribution[];
  raw_total: number;
  score: number;
  cap: number;
  capped: boolean;
}

export interface CaseDetail {
  case: CaseSummary;
  facts: DecisionFacts;
  explanation: Explanation | null;
  /** Null when the scorer cannot be replayed exactly: the recorded facts stand alone. */
  score_breakdown?: ScoreBreakdown | null;
  /** The customer's CPF as people see it (***.456.789-**); null when none was sent (ADR-0051). */
  masked_cpf?: string | null;
}

/** An earlier decision of the same customer. No subject or device id (ADR-0044). */
export interface HistoryItem {
  event_id: string;
  decided_at: string;
  consumer_id: string;
  use_case: string;
  channel: string;
  value_brl: Money | null;
  outcome: string;
  score: number;
  reason_codes: string[];
  same_device: boolean;
  verdict: Verdict | null;
}

export interface HistorySummary {
  decisions: number;
  by_outcome: Record<string, number>;
  verdicts: Record<string, number>;
  devices: number;
}

export interface CaseHistory {
  items: HistoryItem[];
  summary: HistorySummary;
  limit: number;
  truncated: boolean;
}

export interface OpinionResult {
  event_id: string;
  opinion: CaseOpinion;
  cached: boolean;
  run_id: string;
  proposal_id: string;
  requested_by: string;
}

export interface VerdictResult {
  verdict_id: string;
  event_id: string;
  verdict: Verdict;
  reviewer: string;
  decided_at: string;
  agent_recommendation: Verdict | null;
  agreed_with_agent: boolean | null;
  late: boolean;
}

/** One decision in the explorer (ADR-0045). No subject or device id. */
export interface DecisionRow {
  sequence: number;
  event_id: string;
  decided_at: string;
  consumer_id: string;
  cost_center: string;
  use_case: string;
  channel: string;
  value_brl: Money | null;
  outcome: string;
  score: number | null;
  reason_codes: string[];
  selected_factor: string | null;
  policy_version: string | null;
  latency_ms: number | null;
  cost_brl: Money | null;
  degraded: boolean;
  shadow_diverges: boolean | null;
  /** The app signals' audit marker (ADR-0052): `device` sensors or a demo `scenario`; null: none. */
  app_source: AppSource | null;
  /** The demo scenario id when `app_source` is `scenario`: shown as a "DEMO" badge. */
  app_scenario: string | null;
}

export type AppSource = "device" | "scenario";

/** One decision found by ``POST /ops/search``; ``pending_review``: waiting for a verdict now. */
export interface CustomerSearchHit extends DecisionRow {
  pending_review: boolean;
}

/** What ``POST /ops/search`` took the query for, and what it found (ADR-0051). */
export interface CustomerSearchResult {
  kind: "cpf" | "case" | "invalid_cpf" | "unrecognized";
  /** Only for a CPF search: the CPF masked. Never the CPF itself. */
  masked_cpf: string | null;
  customers: number;
  hits: CustomerSearchHit[];
}

export interface DecisionPage {
  items: DecisionRow[];
  limit: number;
  /** Pass back as `before` for older decisions; null on the last page. */
  next_before: number | null;
}

export type TraceStageName = "enrichment" | "scoring" | "policy" | "rules" | "shadow";

export interface CostItem {
  category: string;
  item: string;
  provider: string;
  cost_brl: Money;
  price_version: string;
}

export interface TraceStep {
  name: string;
  status: string;
  latency_ms: number | null;
  cost_brl: Money;
  costs: CostItem[];
  reason_codes: string[];
  facts: Record<string, unknown>;
}

export interface TraceStage {
  stage: TraceStageName;
  /** Null for decisions recorded before stage times existed. */
  latency_ms: number | null;
  cost_brl: Money;
  steps: TraceStep[];
}

export interface DecisionTrace {
  event_id: string;
  decided_at: string;
  consumer_id: string;
  cost_center: string;
  business_unit: string;
  use_case: string;
  channel: string;
  value_brl: Money | null;
  outcome: string;
  required_assurance: string;
  selected_factor: string | null;
  reason_codes: string[];
  score: number;
  degraded: boolean;
  policy_version: string;
  scorer_version: string;
  latency_ms: number | null;
  measured_ms: number | null;
  cost_brl: Money;
  estimated_factor_cost_brl: Money;
  stages: TraceStage[];
  other_costs: CostItem[];
  app_scenario: string | null;
  /** The app signals as audited facts (ADR-0052, 5.8); null when the event had none. */
  app_signals: AppSignalsTrace | null;
}

/** What the shadow app rules (rules-v4) recorded: results only, never a cadence value. */
export interface AppRulesTrace {
  scorer_version: string;
  score: number | null;
  weights: string | null;
  typing_measured: boolean;
  sample_size: number | null;
  baseline_available: boolean | null;
  baseline_count: number | null;
  pix_count_1h: number | null;
  reason_codes: string[];
}

export type AppSectionState = "present" | "absent";
export type LocationPermission = "granted" | "denied" | "unavailable";
export type NetworkKind = "wifi" | "cellular" | "offline" | "unknown";

/** Which app-signals-v1 sections the app sent, from the audit marker (ADR-0052, 5.8b). */
export interface AppSectionsTrace {
  device: AppSectionState;
  location: AppSectionState;
  network: AppSectionState;
  typing: AppSectionState;
  touch: AppSectionState;
  /** null when the location section was not sent. */
  location_permission: LocationPermission | null;
  /** null when the network section was not sent. */
  network_kind: NetworkKind | null;
}

/** No signal value ever: no cell, no network id, no hash, no rhythm. */
export interface AppSignalsTrace {
  schema_version: string;
  source: AppSource;
  scenario: string | null;
  location_recorded: boolean;
  wifi_network_recorded: boolean;
  reason_codes: string[];
  shadow: AppRulesTrace | null;
  /** pt-BR text of each app reason code (ADR-0020). */
  glossary: Record<string, string>;
  /** null for a decision recorded before 5.8b ("not recorded"). */
  sections: AppSectionsTrace | null;
}

// -- overview per role (ADR-0046) ---------------------------------------------------------------
export type Outcome = "allow" | "step_up" | "deny" | "manual_review";
export type VerdictName = "legitimate" | "fraud" | "inconclusive";

export interface OutcomeMix {
  total: number;
  by_outcome: Record<Outcome, number>;
}

export interface QueueHealth {
  pending: number;
  truncated: boolean;
  live_deadline: number;
  urgent: number;
  passed_deadline: number;
  no_deadline: number;
  oldest_decided_at: string | null;
}

export interface VerdictDay {
  /** `YYYY-MM-DD`, a Brasília calendar day. */
  day: string;
  verdicts: number;
  with_opinion: number;
  agreed: number;
}

export interface VerdictStats {
  verdicts: number;
  truncated: boolean;
  by_verdict: Record<VerdictName, number>;
  late: number;
  with_opinion: number;
  agreed: number;
  /** Decimal string 0–1; null when no verdict had an agent opinion. */
  agreement_rate: string | null;
  days: VerdictDay[];
}

export interface AnalystOverview {
  generated_at: string;
  window_days: number;
  since: string;
  until: string;
  queue: QueueHealth;
  verdicts: VerdictStats;
  decisions: OutcomeMix;
}

export interface SpendDay {
  day: string;
  spent_brl: Money;
}

export interface Burn {
  days_elapsed: number;
  days_in_month: number;
  per_day_brl: Money;
  projected_brl: Money;
  projected_pct: string | null;
  projected_over_budget: boolean;
}

export interface NorthStar {
  secured: number;
  frictionless: number;
  challenges_passed: number;
  spent_brl: Money;
  secured_per_brl: string | null;
  cost_per_secured_brl: Money | null;
}

export interface FinopsOverview {
  period: string;
  generated_at: string;
  spent_brl: Money;
  budget_brl: Money;
  consumed_pct: string | null;
  burn: Burn;
  days: SpendDay[];
  decisions: OutcomeMix;
  frictionless_rate: string | null;
  north_star: NorthStar;
}

// -- cost explorer (ADR-0047) -------------------------------------------------------------------
export type Overrun = "reached" | "forecast" | "within" | "no_budget";

export interface CategoryDay {
  day: string;
  total_brl: Money;
  by_category: Record<CostCategory, Money>;
}

export interface CenterSeries {
  cost_center: string;
  business_unit: string;
  budget_brl: Money | null;
  spent_brl: Money;
  burn: Burn;
  overrun: Overrun;
  /** `YYYY-MM-DD`: the day the budget was passed, or will be at this pace. */
  overrun_on: string | null;
  days: SpendDay[];
}

export interface ItemCost {
  category: CostCategory;
  item: string;
  provider: string;
  events: number;
  total_brl: Money;
  avg_brl: Money;
  /** Decimal string 0–1. */
  share: string;
}

export interface CostExplorerReport {
  period: string;
  generated_at: string;
  days_elapsed: number;
  days_in_month: number;
  spent_brl: Money;
  budget_brl: Money;
  days: CategoryDay[];
  cost_centers: CenterSeries[];
  items: ItemCost[];
}

/** `none`, `low`, `substantial` or `high`. */
export type Assurance = "none" | "low" | "substantial" | "high";

export interface OutcomeView {
  outcome: Outcome;
  /** Above `none` only for `step_up`. */
  assurance: Assurance;
}

/** Scores `from_score` to `to_score`, both included (0–100). */
export interface BandView {
  from_score: number;
  to_score: number;
  spec: OutcomeView;
}

/** The security floor of a use case: in code, no consumer policy overrides it. */
export interface FloorView {
  min_assurance: Assurance;
  deny_from_score: number | null;
  block_on_reasons: string[];
  block_outcome: Outcome;
}

export interface UseCaseView {
  use_case: string;
  bands: BandView[];
  /** The bands after the security floor: what a decision gets without a consumer override. */
  effective: BandView[];
  min_confidence: number;
  on_degraded: OutcomeView;
  high_value_from_brl: Money | null;
  high_value_min_assurance: Assurance;
  high_value_on_degraded: OutcomeView | null;
  floor: FloorView;
}

/** A policy-wide rule as recorded; its settings depend on the rule. */
export interface RuleView {
  name: string;
  settings: Record<string, unknown>;
}

export interface PolicyView {
  version: string;
  use_cases: UseCaseView[];
  rules: RuleView[];
}

/** A score range whose effective outcome differs between the active and shadow policy. */
export interface ScoreChange {
  use_case: string;
  from_score: number;
  to_score: number;
  active: OutcomeView;
  shadow: OutcomeView;
}

/** `GET /ops/policies` (ADR-0048): read-only, both roles. */
export interface PolicyOverview {
  active: PolicyView;
  shadow: PolicyView | null;
  changes: ScoreChange[];
}
