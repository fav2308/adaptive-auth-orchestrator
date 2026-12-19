/**
 * A stand-in for the orchestrator's operator API, for the browser tests: it answers `/ops/*`
 * with the SYNTHETIC fixtures of the unit tests, and the role comes from the bearer key, as in
 * the real API (401 for an unknown key, 403 for the wrong role). Run with Node's type stripping:
 * `node e2e/mock-ops-api.ts`.
 */
import { createServer, type ServerResponse } from "node:http";

import {
  analystOverview,
  caseDetail,
  caseSummary,
  costExplorer,
  decisionRow,
  decisionTrace,
  EVENT_ID,
  finopsOverview,
  LLM,
  OTHER_EVENT_ID,
  policyOverview,
  SHOWBACK,
} from "../test/fixtures.ts";

export const E2E_KEYS = {
  analyst: "e2e-analyst-key",
  finops: "e2e-finops-key",
} as const;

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
        event_id: "5e6f7a8b-9c0d-4e1f-8a2b-3c4d5e6f7a8b",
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
    body: () => caseDetail(OTHER),
  },
  {
    pattern: /^\/ops\/reviews\/[0-9a-f-]{36}\/history(\?.*)?$/,
    role: "analyst",
    body: () => history(),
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
  const route = ROUTES.find((candidate) => candidate.pattern.test(url));
  if (!route) return send(response, 404, { error: "NOT_FOUND" });
  if (route.role && route.role !== role)
    return send(response, 403, { error: "FORBIDDEN" });
  return send(response, 200, route.body());
}).listen(PORT, "127.0.0.1", () => console.log(`mock ops API on :${PORT}`));
