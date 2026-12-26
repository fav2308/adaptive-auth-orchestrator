import type {
  AgentCostReport,
  AnalystOverview,
  AppSignalsTrace,
  CaseDetail,
  CaseOpinion,
  CaseSummary,
  CostExplorerReport,
  DecisionRow,
  DecisionTrace,
  FinopsOverview,
  OpsShowback,
  PolicyOverview,
  PolicyView,
  UseCaseView,
  ShowbackReport,
} from "@/lib/types";

/** SYNTHETIC API responses, shaped like `/ops/showback` and `/ops/llm-costs`. */
export function center(
  overrides: Partial<ShowbackReport> = {},
): ShowbackReport {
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

/** A SYNTHETIC CPF (orchestrator.domain.cpf.synthetic_cpf(7)): never a real person's. */
export const SYNTHETIC_CPF = "10005543339";
export const SYNTHETIC_CPF_MASKED = "***.055.433-**";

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
  rationale:
    "Conta nova com Pix acima do limite para destinatário desconhecido.",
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
    app_source: null,
    app_scenario: null,
    ...overrides,
  };
}

export function decisionTrace(
  overrides: Partial<DecisionTrace> = {},
): DecisionTrace {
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
    app_scenario: null,
    app_signals: null,
    ...overrides,
  };
}

/** A SYNTHETIC decision from the app's demo panel (ADR-0052 §3), shaped like the API's trace. */
export const SCENARIO_EVENT_ID = "6b7c8d9e-0f1a-4b2c-9d3e-4f5a6b7c8d9e";
/** A real app decision recorded before 5.8b: its marker has no sections ("not recorded"). */
export const LEGACY_APP_EVENT_ID = "7c8d9e0f-1a2b-4c3d-8e4f-5a6b7c8d9e0f";

export function appSignalsTrace(overrides: Partial<AppSignalsTrace> = {}): AppSignalsTrace {
  return {
    schema_version: "app-signals-v1",
    source: "scenario",
    scenario: "new_wifi",
    location_recorded: true,
    wifi_network_recorded: true,
    reason_codes: [],
    shadow: {
      scorer_version: "rules-v4",
      score: 62,
      weights: "provisional",
      typing_measured: true,
      sample_size: 8,
      baseline_available: true,
      baseline_count: 6,
      pix_count_1h: null,
      reason_codes: ["WIFI_NEW_NETWORK"],
    },
    glossary: {
      WIFI_NEW_NETWORK: "O app informa uma rede Wi-Fi que o cliente não usou nos últimos 90 dias.",
    },
    sections: {
      device: "present",
      location: "present",
      network: "present",
      typing: "present",
      touch: "absent",
      location_permission: "granted",
      network_kind: "wifi",
    },
    ...overrides,
  };
}

export function scenarioTrace(overrides: Partial<DecisionTrace> = {}): DecisionTrace {
  return decisionTrace({
    event_id: SCENARIO_EVENT_ID,
    consumer_id: "bank-app",
    cost_center: "CC-5500",
    use_case: "login",
    value_brl: null,
    outcome: "allow",
    reason_codes: [],
    app_scenario: "new_wifi",
    app_signals: appSignalsTrace(),
    ...overrides,
  });
}

export function analystOverview(
  overrides: Partial<AnalystOverview> = {},
): AnalystOverview {
  return {
    generated_at: "2026-12-17T13:05:00Z",
    window_days: 3,
    since: "2026-12-15T03:00:00Z",
    until: "2026-12-17T13:05:00Z",
    queue: {
      pending: 4,
      truncated: false,
      live_deadline: 2,
      urgent: 1,
      passed_deadline: 1,
      no_deadline: 1,
      oldest_decided_at: "2026-12-17T11:05:00Z",
    },
    verdicts: {
      verdicts: 5,
      truncated: false,
      by_verdict: { legitimate: 3, fraud: 2, inconclusive: 0 },
      late: 1,
      with_opinion: 4,
      agreed: 3,
      agreement_rate: "0.7500",
      days: [
        { day: "2026-12-15", verdicts: 2, with_opinion: 2, agreed: 1 },
        { day: "2026-12-16", verdicts: 0, with_opinion: 0, agreed: 0 },
        { day: "2026-12-17", verdicts: 3, with_opinion: 2, agreed: 2 },
      ],
    },
    decisions: {
      total: 10,
      by_outcome: { allow: 6, step_up: 2, deny: 0, manual_review: 2 },
    },
    ...overrides,
  };
}

export function finopsOverview(
  overrides: Partial<FinopsOverview> = {},
): FinopsOverview {
  return {
    period: "2026-12",
    generated_at: "2026-12-17T13:05:00Z",
    spent_brl: "170.0000",
    budget_brl: "310.0000",
    consumed_pct: "54.84",
    burn: {
      days_elapsed: 17,
      days_in_month: 31,
      per_day_brl: "10.0000",
      projected_brl: "310.0000",
      projected_pct: "100.00",
      projected_over_budget: false,
    },
    days: [
      { day: "2026-12-16", spent_brl: "4.0000" },
      { day: "2026-12-17", spent_brl: "20.0000" },
    ],
    decisions: {
      total: 8,
      by_outcome: { allow: 6, step_up: 1, deny: 1, manual_review: 0 },
    },
    frictionless_rate: "0.7500",
    north_star: {
      secured: 7,
      frictionless: 6,
      challenges_passed: 1,
      spent_brl: "170.0000",
      secured_per_brl: "0.0412",
      cost_per_secured_brl: "24.2857",
    },
    ...overrides,
  };
}

export function costExplorer(
  overrides: Partial<CostExplorerReport> = {},
): CostExplorerReport {
  const burn = {
    days_elapsed: 2,
    days_in_month: 31,
    per_day_brl: "60.0000",
    projected_brl: "1860.0000",
    projected_pct: "1860.00",
    projected_over_budget: true,
  };
  return {
    period: "2026-12",
    generated_at: "2026-12-02T13:05:00Z",
    days_elapsed: 2,
    days_in_month: 31,
    spent_brl: "121.0000",
    budget_brl: "1100.0000",
    days: [
      {
        day: "2026-12-01",
        total_brl: "61.0000",
        by_category: {
          factor: "40.0000",
          enrichment: "21.0000",
          llm: "0.0000",
        },
      },
      {
        day: "2026-12-02",
        total_brl: "60.0000",
        by_category: {
          factor: "30.0000",
          enrichment: "29.0000",
          llm: "1.0000",
        },
      },
    ],
    cost_centers: [
      {
        cost_center: "CC-3300",
        business_unit: "payments",
        budget_brl: "100.0000",
        spent_brl: "120.0000",
        burn,
        overrun: "reached",
        overrun_on: "2026-12-02",
        days: [
          { day: "2026-12-01", spent_brl: "60.0000" },
          { day: "2026-12-02", spent_brl: "60.0000" },
        ],
      },
      {
        cost_center: "CC-4120",
        business_unit: "cards",
        budget_brl: "1000.0000",
        spent_brl: "1.0000",
        burn: {
          ...burn,
          per_day_brl: "0.5000",
          projected_brl: "15.5000",
          projected_pct: "1.55",
          projected_over_budget: false,
        },
        overrun: "within",
        overrun_on: null,
        days: [
          { day: "2026-12-01", spent_brl: "1.0000" },
          { day: "2026-12-02", spent_brl: "0.0000" },
        ],
      },
    ],
    items: [
      {
        category: "factor",
        item: "face_match",
        provider: "face-sim",
        events: 10,
        total_brl: "70.0000",
        avg_brl: "7.0000",
        share: "0.5785",
      },
      {
        category: "enrichment",
        item: "bureau_check",
        provider: "bureau-sim",
        events: 100,
        total_brl: "50.0000",
        avg_brl: "0.5000",
        share: "0.4132",
      },
      {
        category: "llm",
        item: "case_review",
        provider: "llm-fake",
        events: 1,
        total_brl: "1.0000",
        avg_brl: "1.0000",
        share: "0.0083",
      },
    ],
    ...overrides,
  };
}

function caseView(
  useCase: string,
  overrides: Partial<UseCaseView> = {},
): UseCaseView {
  return {
    use_case: useCase,
    bands: [
      {
        from_score: 0,
        to_score: 29,
        spec: { outcome: "allow", assurance: "none" },
      },
      {
        from_score: 30,
        to_score: 69,
        spec: { outcome: "step_up", assurance: "low" },
      },
      {
        from_score: 70,
        to_score: 100,
        spec: { outcome: "manual_review", assurance: "none" },
      },
    ],
    effective: [
      {
        from_score: 0,
        to_score: 29,
        spec: { outcome: "allow", assurance: "none" },
      },
      {
        from_score: 30,
        to_score: 69,
        spec: { outcome: "step_up", assurance: "low" },
      },
      {
        from_score: 70,
        to_score: 100,
        spec: { outcome: "manual_review", assurance: "none" },
      },
    ],
    min_confidence: 0.7,
    on_degraded: { outcome: "step_up", assurance: "substantial" },
    high_value_from_brl: null,
    high_value_min_assurance: "none",
    high_value_on_degraded: null,
    floor: {
      min_assurance: "none",
      deny_from_score: null,
      block_on_reasons: ["KYC_REJECTED"],
      block_outcome: "deny",
    },
    ...overrides,
  };
}

/** A SYNTHETIC policy shaped like `/ops/policies`: the Pix floor denies from 90. */
export function policyView(version = "policy-v4"): PolicyView {
  return {
    version,
    use_cases: [
      caseView("login"),
      caseView("pix", {
        // The floor's minimum assurance raises 0–29 to a step-up; it denies from 90.
        effective: [
          {
            from_score: 0,
            to_score: 69,
            spec: { outcome: "step_up", assurance: "low" },
          },
          {
            from_score: 70,
            to_score: 89,
            spec: { outcome: "manual_review", assurance: "none" },
          },
          {
            from_score: 90,
            to_score: 100,
            spec: { outcome: "deny", assurance: "none" },
          },
        ],
        high_value_from_brl: "1000.00",
        high_value_min_assurance: "substantial",
        high_value_on_degraded: { outcome: "deny", assurance: "none" },
        floor: {
          min_assurance: "low",
          deny_from_score: 90,
          block_on_reasons: ["KYC_REJECTED"],
          block_outcome: "deny",
        },
      }),
    ],
    rules: [
      {
        name: "new_account_pix_limit",
        settings: {
          max_account_age_days: 30,
          limit_brl: "3000.00",
          window_hours: 24,
        },
      },
      { name: "sim_check", settings: { max_days: 7 } },
    ],
  };
}

export function policyOverview(
  overrides: Partial<PolicyOverview> = {},
): PolicyOverview {
  const shadow = policyView("policy-v5");
  return {
    active: policyView(),
    shadow: {
      ...shadow,
      use_cases: shadow.use_cases.map((uc) =>
        uc.use_case === "pix" ? { ...uc, high_value_from_brl: "500.00" } : uc,
      ),
      rules: [
        {
          name: "new_account_pix_limit",
          settings: {
            max_account_age_days: 30,
            limit_brl: "2000.00",
            window_hours: 24,
          },
        },
        { name: "bureau_selfie", settings: { use_cases: ["profile_change"] } },
      ],
    },
    changes: [
      {
        use_case: "login",
        from_score: 30,
        to_score: 49,
        active: { outcome: "step_up", assurance: "low" },
        shadow: { outcome: "step_up", assurance: "substantial" },
      },
    ],
    ...overrides,
  };
}
