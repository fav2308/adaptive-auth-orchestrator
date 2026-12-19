import type { AgentCostReport, OpsShowback, ShowbackReport } from "@/lib/types";

/** SYNTHETIC API responses, shaped like `/ops/showback` and `/ops/llm-costs`. */
export function center(overrides: Partial<ShowbackReport> = {}): ShowbackReport {
  return {
    period: "2026-12",
    cost_center: "CC-4120",
    business_unit: "cards",
    budget_brl: "1000.0000",
    spent_brl: "850.5000",
    over_budget_brl: "0.0000",
    consumed_pct: "85.05",
    remaining_brl: "149.5000",
    lines: [
      {
        consumer_id: "cards-app",
        use_case: "login",
        category: "enrichment",
        item: "device_fingerprint",
        provider: "sim-device",
        price_version: "synthetic-2026-12",
        events: 1200,
        total_brl: "600.0000",
        over_budget_brl: "0.0000",
      },
      {
        consumer_id: "cards-app",
        use_case: "pix",
        category: "factor",
        item: "otp_sms",
        provider: "sim-otp",
        price_version: "synthetic-2026-12",
        events: 500,
        total_brl: "250.4000",
        over_budget_brl: "0.0000",
      },
      {
        consumer_id: "risk-platform",
        use_case: "pix",
        category: "llm",
        item: "llm_tokens",
        provider: "anthropic",
        price_version: "synthetic-2026-12",
        events: 2,
        total_brl: "0.1000",
        over_budget_brl: "0.0000",
      },
    ],
    alerts: [
      {
        alert_id: "00000000-0000-4000-8000-000000000080",
        cost_center: "CC-4120",
        period: "2026-12",
        threshold_pct: 80,
        budget_brl: "1000.0000",
        spent_brl: "801.0000",
        triggered_by_event_id: "00000000-0000-4000-8000-000000000001",
        raised_at: "2026-12-10T15:30:00Z",
      },
    ],
    ...overrides,
  };
}

export const SHOWBACK: OpsShowback = {
  period: "2026-12",
  spent_brl: "1150.5000",
  budget_brl: "1500.0000",
  cost_centers: [
    center(),
    center({
      cost_center: "CC-3300",
      business_unit: "payments",
      budget_brl: "500.0000",
      spent_brl: "300.0000",
      over_budget_brl: "40.0000",
      consumed_pct: "108.00",
      remaining_brl: "-40.0000",
      lines: [
        {
          consumer_id: "pix-app",
          use_case: "pix",
          category: "factor",
          item: "face_bureau_match",
          provider: "sim-face",
          price_version: "synthetic-2026-12",
          events: 30,
          total_brl: "300.0000",
          over_budget_brl: "40.0000",
        },
      ],
      alerts: [],
    }),
    center({
      cost_center: "CC-0001",
      business_unit: "unregistered",
      budget_brl: null,
      spent_brl: "0.0000",
      consumed_pct: null,
      remaining_brl: null,
      lines: [],
      alerts: [],
    }),
  ],
};

export const LLM: AgentCostReport = {
  runs: 3,
  by_agent: [
    {
      agent: "case-reviewer",
      runs: 2,
      completed: 2,
      llm_calls: 2,
      input_tokens: 4200,
      output_tokens: 900,
      cost_brl: "0.0800",
    },
    {
      agent: "decision-explainer",
      runs: 1,
      completed: 1,
      llm_calls: 1,
      input_tokens: 1800,
      output_tokens: 300,
      cost_brl: "0.0200",
    },
  ],
  by_cost_center: { "CC-9100": "0.0800", "CC-4120": "0.0200" },
  total_brl: "0.1000",
};
