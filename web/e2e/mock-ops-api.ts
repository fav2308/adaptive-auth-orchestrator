/**
 * A stand-in for the orchestrator's operator API, for the browser tests: it answers `/ops/*`
 * with the SYNTHETIC fixtures of the unit tests, and the role comes from the bearer key, as in
 * the real API (401 for an unknown key, 403 for the wrong role). Run with Node's type stripping:
 * `node e2e/mock-ops-api.ts`.
 */
import { createServer, type ServerResponse } from "node:http";

import {
  analystOverview,
  appSignalsTrace,
  caseDetail,
  caseSummary,
  costExplorer,
  decisionRow,
  decisionTrace,
  EVENT_ID,
  finopsOverview,
  LEGACY_APP_EVENT_ID,
  LLM,
  OTHER_EVENT_ID,
  policyOverview,
  SCENARIO_EVENT_ID,
  scenarioTrace,
  SHOWBACK,
  SYNTHETIC_CPF,
  SYNTHETIC_CPF_MASKED,
} from "../test/fixtures.ts";

export const E2E_KEYS = {
  analyst: "e2e-analyst-key",
  finops: "e2e-finops-key",
} as const;

/**
 * The SYNTHETIC CPF linked to the held Pix's customer (orchestrator.domain.cpf.synthetic_cpf(7)):
 * the analyst finds the case by it, and only its mask ever comes back, as from the real API.
 */
const E2E_CPF = SYNTHETIC_CPF;
const MASKED_CPF = SYNTHETIC_CPF_MASKED;
/** The customer's earlier Pix, already judged: found by the CPF, opened on its trace. */
const EARLIER_EVENT_ID = "5e6f7a8b-9c0d-4e1f-8a2b-3c4d5e6f7a8b";

const PORT = Number(process.env.MOCK_OPS_PORT ?? 3901);

function send(response: ServerResponse, status: number, body: unknown): void {
  response.writeHead(status, { "Content-Type": "application/json" });
  response.end(JSON.stringify(body));
}

/** A held Pix due in 25 minutes, so the case shows its deadline. */
function heldPix() {
  const now = Date.now();
  return {
    decided_at: new Date(now - 5 * 60_000).toISOString(),
    review_deadline: new Date(now + 25 * 60_000).toISOString(),
  };
}

/** The second case: an older one without a deadline, next in the queue. */
const OTHER = { event_id: OTHER_EVENT_ID, review_deadline: null, score: 40 };

/** Points replayed by the API for the held Pix (ADR-0044); the policy code carries none. */
function detailWithBreakdown(overrides: Record<string, unknown>) {
  const detail = caseDetail(overrides);
  detail.masked_cpf = MASKED_CPF;
  detail.facts.reason_codes = [
    "NEW_DEVICE",
    "HIGH_VALUE_TRANSACTION",
    "NEW_ACCOUNT_PIX_LIMIT",
  ];
  detail.facts.score = 35;
  detail.score_breakdown = {
    scorer_version: "rules-v1",
    contributions: [
      { reason_code: "NEW_DEVICE", points: 20 },
      { reason_code: "HIGH_VALUE_TRANSACTION", points: 15 },
    ],
    raw_total: 35,
    score: 35,
    cap: 100,
    capped: false,
  };
  return detail;
}

/** One earlier decision of the same customer, already judged fraud. */
function history() {
  return {
    items: [
      {
        event_id: EARLIER_EVENT_ID,
        decided_at: new Date(Date.now() - 2 * 86_400_000).toISOString(),
        consumer_id: "pix-app",
        use_case: "pix",
        channel: "app",
        value_brl: "900.00",
        outcome: "manual_review",
        score: 60,
        reason_codes: ["NEW_DEVICE"],
        same_device: true,
        verdict: "fraud",
      },
    ],
    summary: {
      decisions: 1,
      by_outcome: { manual_review: 1 },
      verdicts: { fraud: 1 },
      devices: 1,
    },
    limit: 20,
    truncated: false,
  };
}

/** The CPF's check digits, as the API checks them. */
function validCpf(digits: string): boolean {
  if (!/^\d{11}$/.test(digits) || /^(\d)\1{10}$/.test(digits)) return false;
  const check = (length: number) => {
    let sum = 0;
    for (let i = 0; i < length; i++) sum += Number(digits[i]) * (length + 1 - i);
    return ((sum * 10) % 11) % 10;
  };
  return check(9) === Number(digits[9]) && check(10) === Number(digits[10]);
}

/** `POST /ops/search` (ADR-0051): by CPF (masked back) or by the start of a case id. */
function searchAnswer(query: string) {
  const empty = { masked_cpf: null, customers: 0, hits: [] };
  const digits = query.replace(/[.\-\s]/g, "");
  if (/^\d{11}$/.test(digits)) {
    if (!validCpf(digits)) return { kind: "invalid_cpf", ...empty };
    if (digits !== E2E_CPF) return { kind: "cpf", ...empty, masked_cpf: `***.${digits.slice(3, 6)}.${digits.slice(6, 9)}-**` };
    const now = Date.now();
    return {
      kind: "cpf",
      masked_cpf: MASKED_CPF,
      customers: 1,
      hits: [
        { ...decisionRow({ decided_at: new Date(now - 5 * 60_000).toISOString() }), pending_review: true },
        {
          ...decisionRow({
            event_id: EARLIER_EVENT_ID,
            sequence: 30,
            score: 60,
            degraded: false,
            decided_at: new Date(now - 2 * 86_400_000).toISOString(),
          }),
          pending_review: false,
        },
      ],
    };
  }
  const prefix = query.toLowerCase();
  if (!/^[0-9a-f-]+$/.test(prefix) || prefix.replace(/-/g, "").length < 4) {
    return { kind: "unrecognized", ...empty };
  }
  const hits = [
    { ...decisionRow(), pending_review: true },
    { ...decisionRow({ event_id: OTHER_EVENT_ID, sequence: 41, score: 40 }), pending_review: true },
    { ...decisionRow({ event_id: EARLIER_EVENT_ID, sequence: 30, score: 60 }), pending_review: false },
  ].filter((hit) => hit.event_id.startsWith(prefix));
  return { kind: "case", ...empty, hits };
}

const ROUTES: {
  pattern: RegExp;
  role: "analyst" | "finops" | null;
  body: () => unknown;
}[] = [
  { pattern: /^\/ops\/showback(\?.*)?$/, role: "finops", body: () => SHOWBACK },
  { pattern: /^\/ops\/llm-costs$/, role: "finops", body: () => LLM },
  {
    pattern: /^\/ops\/costs(\?.*)?$/,
    role: "finops",
    body: () => costExplorer(),
  },
  { pattern: /^\/ops\/policies$/, role: null, body: () => policyOverview() },
  {
    pattern: /^\/ops\/reviews(\?.*)?$/,
    role: "analyst",
    body: () => [caseSummary(heldPix()), caseSummary(OTHER)],
  },
  {
    pattern: new RegExp(`^/ops/reviews/${EVENT_ID}$`),
    role: "analyst",
    body: () => detailWithBreakdown(heldPix()),
  },
  {
    pattern: new RegExp(`^/ops/reviews/${OTHER_EVENT_ID}$`),
    role: "analyst",
    // The second case came from the app's demo panel (ADR-0052 §3): the case shows DEMO.
    body: () => {
      const detail = caseDetail(OTHER);
      detail.facts.app_scenario = "sim_swap";
      return detail;
    },
  },
  {
    pattern: /^\/ops\/reviews\/[0-9a-f-]{36}\/history(\?.*)?$/,
    role: "analyst",
    body: () => history(),
  },
  {
    // The demo panel's decisions (ADR-0052): only the app's scenario events, marked DEMO.
    pattern: /^\/ops\/decisions\?(.*&)?origin=scenario(&.*)?$/,
    role: null,
    body: () => ({
      items: [
        decisionRow({
          event_id: SCENARIO_EVENT_ID,
          sequence: 50,
          consumer_id: "bank-app",
          cost_center: "CC-5500",
          use_case: "login",
          value_brl: null,
          outcome: "allow",
          score: 10,
          reason_codes: [],
          degraded: false,
          shadow_diverges: true,
          app_source: "scenario",
          app_scenario: "new_wifi",
          decided_at: new Date(Date.now() - 2 * 60_000).toISOString(),
        }),
      ],
      limit: 50,
      next_before: null,
    }),
  },
  {
    pattern: /^\/ops\/decisions(\?.*)?$/,
    role: null,
    body: () => ({
      items: [
        decisionRow({
          decided_at: new Date(Date.now() - 5 * 60_000).toISOString(),
        }),
        decisionRow({
          event_id: OTHER_EVENT_ID,
          sequence: 41,
          outcome: "allow",
          score: 5,
          degraded: false,
          shadow_diverges: false,
          decided_at: new Date(Date.now() - 60 * 60_000).toISOString(),
        }),
      ],
      limit: 50,
      next_before: 41,
    }),
  },
  {
    pattern: new RegExp(`^/ops/decisions/${EVENT_ID}/trace$`),
    role: null,
    body: () => decisionTrace(),
  },
  {
    pattern: new RegExp(`^/ops/decisions/${SCENARIO_EVENT_ID}/trace$`),
    role: null,
    body: () => scenarioTrace(),
  },
  {
    // A real app decision recorded before 5.8b: the marker has no sections ("not recorded").
    pattern: new RegExp(`^/ops/decisions/${LEGACY_APP_EVENT_ID}/trace$`),
    role: null,
    body: () =>
      scenarioTrace({
        event_id: LEGACY_APP_EVENT_ID,
        app_scenario: null,
        app_signals: appSignalsTrace({ source: "device", scenario: null, sections: null }),
      }),
  },
  {
    pattern: new RegExp(`^/ops/decisions/${EARLIER_EVENT_ID}/trace$`),
    role: null,
    body: () => decisionTrace({ event_id: EARLIER_EVENT_ID }),
  },
  {
    pattern: /^\/ops\/overview\/analyst(\?.*)?$/,
    role: "analyst",
    body: () => ({
      ...analystOverview(),
      queue: {
        ...analystOverview().queue,
        pending: 2,
        urgent: 0,
        passed_deadline: 0,
      },
    }),
  },
  {
    pattern: /^\/ops\/overview\/finops(\?.*)?$/,
    role: "finops",
    body: () => finopsOverview(),
  },
];

/** A verdict is accepted and not kept: every test sees the same queue. */
const VERDICT = /^\/ops\/reviews\/([0-9a-f-]{36})\/verdict$/;

createServer((request, response) => {
  const key = (request.headers.authorization ?? "").replace(/^Bearer /, "");
  const role = Object.entries(E2E_KEYS).find(([, value]) => value === key)?.[0];
  const url = request.url ?? "/";
  if (url === "/health") return send(response, 200, { status: "ok" });
  if (!role) return send(response, 401, { error: "UNAUTHENTICATED" });
  if (url === "/ops/me")
    return send(response, 200, { operator_id: `${role}-e2e`, role });
  const verdict = VERDICT.exec(url);
  if (request.method === "POST" && verdict) {
    if (role !== "analyst") return send(response, 403, { error: "FORBIDDEN" });
    const eventId = verdict[1]!;
    let raw = "";
    request.on("data", (chunk: Buffer) => (raw += chunk));
    request.on("end", () => {
      const body = JSON.parse(raw || "{}") as { verdict?: string };
      send(response, 201, {
        verdict_id: "00000000-0000-4000-8000-000000000001",
        event_id: eventId,
        verdict: body.verdict,
        reviewer: "analyst-e2e",
        decided_at: new Date().toISOString(),
        agent_recommendation: null,
        agreed_with_agent: null,
        late: false,
      });
    });
    return;
  }
  if (request.method === "POST" && url === "/ops/search") {
    if (role !== "analyst") return send(response, 403, { error: "FORBIDDEN" });
    let raw = "";
    request.on("data", (chunk: Buffer) => (raw += chunk));
    request.on("end", () => {
      const body = JSON.parse(raw || "{}") as { query?: string };
      send(response, 200, searchAnswer(String(body.query ?? "")));
    });
    return;
  }
  const route = ROUTES.find((candidate) => candidate.pattern.test(url));
  if (!route) return send(response, 404, { error: "NOT_FOUND" });
  if (route.role && route.role !== role)
    return send(response, 403, { error: "FORBIDDEN" });
  return send(response, 200, route.body());
}).listen(PORT, "127.0.0.1", () => console.log(`mock ops API on :${PORT}`));
