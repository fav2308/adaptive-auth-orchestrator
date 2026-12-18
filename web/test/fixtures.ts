import type {
  AgentCostReport,
  CaseDetail,
  CaseOpinion,
  CaseSummary,
  DecisionRow,
  DecisionTrace,
  OpsShowback,
  ShowbackReport,
} from "@/lib/types";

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

export const EVENT_ID = "3f1c2a9e-7b4d-4e21-9c55-0a1b2c3d4e5f";
export const OTHER_EVENT_ID = "8a7b6c5d-4e3f-4a2b-8c1d-0e9f8a7b6c5d";

/** SYNTHETIC case in manual review, shaped like `/ops/reviews/{id}`. */
export function caseSummary(overrides: Partial<CaseSummary> = {}): CaseSummary {
  return {
    event_id: EVENT_ID,
    decided_at: "2026-12-17T13:00:00Z",
    consumer_id: "pix-app",
    use_case: "pix",
    score: 72,
    reason_codes: ["NEW_ACCOUNT_PIX_LIMIT"],
    review_deadline: "2026-12-17T13:30:00Z",
    deadline_passed: false,
    opinion: null,
    ...overrides,
  };
}

export const OPINION: CaseOpinion = {
  recommendation: "fraud",
  confidence: "medium",
  rationale: "Conta nova com Pix acima do limite para destinatário desconhecido.",
  evidence: [
    { source: "decision", fact: "NEW_ACCOUNT_PIX_LIMIT" },
    { source: "history", fact: "Nenhum Pix anterior para este destinatário." },
  ],
};

export function caseDetail(overrides: Partial<CaseSummary> = {}): CaseDetail {
  return {
    case: caseSummary(overrides),
    facts: {
      decision_audit_id: "0d9c8b7a-6f5e-4d3c-8b2a-1f0e9d8c7b6a",
      event_id: EVENT_ID,
      decided_at: "2026-12-17T13:00:00Z",
      use_case: "pix",
      channel: "app",
      value_brl: "1500.00",
      outcome: "manual_review",
      required_assurance: "high",
      selected_factor: null,
      reason_codes: ["NEW_ACCOUNT_PIX_LIMIT"],
      glossary: {
        NEW_ACCOUNT_PIX_LIMIT:
          "Conta aberta há pouco tempo com Pix acima do limite de 24 horas: o Pix fica retido para revisão manual.",
      },
      score: 72,
      confidence: 0.85,
      degraded: false,
      policy_version: "policy-v4",
      scorer_version: "scorer-v2",
      device: { trust: "new_device" },
      bureau: null,
    },
    explanation: null,
  };
}

/** SYNTHETIC decision rows and trace, shaped like `/ops/decisions` (ADR-0045). */
export function decisionRow(overrides: Partial<DecisionRow> = {}): DecisionRow {
  return {
    sequence: 42,
    event_id: EVENT_ID,
    decided_at: "2026-12-17T13:00:00Z",
    consumer_id: "pix-app",
    cost_center: "CC-3300",
    use_case: "pix",
    channel: "app",
    value_brl: "1500.00",
    outcome: "manual_review",
    score: 35,
    reason_codes: ["DEVICE_NEW", "NEW_ACCOUNT_PIX_LIMIT"],
    selected_factor: null,
    policy_version: "policy-v4",
    latency_ms: 271,
    cost_brl: "0.1500",
    degraded: true,
    shadow_diverges: true,
    ...overrides,
  };
}

export function decisionTrace(overrides: Partial<DecisionTrace> = {}): DecisionTrace {
  return {
    event_id: EVENT_ID,
    decided_at: "2026-12-17T13:00:00Z",
    consumer_id: "pix-app",
    cost_center: "CC-3300",
    business_unit: "payments",
    use_case: "pix",
    channel: "app",
    value_brl: "1500.00",
    outcome: "manual_review",
    required_assurance: "high",
    selected_factor: null,
    reason_codes: ["DEVICE_NEW", "NEW_ACCOUNT_PIX_LIMIT"],
    score: 35,
    degraded: true,
    policy_version: "policy-v4",
    scorer_version: "rules-v1",
    latency_ms: 271,
    measured_ms: 265.3,
    cost_brl: "0.1500",
    estimated_factor_cost_brl: "0.0000",
    stages: [
      {
        stage: "enrichment",
        latency_ms: 260,
        cost_brl: "0.1000",
        steps: [
          {
            name: "device-sim",
            status: "ok",
            latency_ms: 12,
            cost_brl: "0.1000",
            costs: [
              {
                category: "enrichment",
                item: "device_fingerprint",
                provider: "device-sim",
                cost_brl: "0.1000",
                price_version: "prices-v1",
              },
            ],
            reason_codes: [],
            facts: {},
          },
          {
            name: "bureau-sim",
            status: "timeout",
            latency_ms: 250,
            cost_brl: "0.0000",
            costs: [],
            reason_codes: [],
            facts: {},
          },
        ],
      },
      {
        stage: "scoring",
        latency_ms: 0.04,
        cost_brl: "0.0000",
        steps: [
          {
            name: "rules-v1",
            status: "degraded",
            latency_ms: null,
            cost_brl: "0.0000",
            costs: [],
            reason_codes: ["DEVICE_NEW"],
            facts: { score: 35, confidence: 0.5 },
          },
        ],
      },
      {
        stage: "rules",
        latency_ms: 5.26,
        cost_brl: "0.0500",
        steps: [
          {
            name: "pix_limit",
            status: "held",
            latency_ms: null,
            cost_brl: "0.0000",
            costs: [],
            reason_codes: [],
            facts: { limit_brl: "1000.00", reason: "NEW_ACCOUNT_PIX_LIMIT" },
          },
          {
            name: "factor",
            status: "none",
            latency_ms: null,
            cost_brl: "0.0000",
            costs: [],
            reason_codes: ["DEVICE_NEW", "NEW_ACCOUNT_PIX_LIMIT"],
            facts: { selected_factor: null, estimated_cost_brl: "0.0000" },
          },
        ],
      },
    ],
    other_costs: [
      {
        category: "enrichment",
        item: "sim_swap_check",
        provider: "carrier-sim",
        cost_brl: "0.0500",
        price_version: "prices-v1",
      },
    ],
    ...overrides,
  };
}
