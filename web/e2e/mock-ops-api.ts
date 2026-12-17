/**
 * A stand-in for the orchestrator's operator API, for the browser tests: it answers `/ops/*`
 * with the SYNTHETIC fixtures of the unit tests, and the role comes from the bearer key, as in
 * the real API (401 for an unknown key, 403 for the wrong role). Run with Node's type stripping:
 * `node e2e/mock-ops-api.ts`.
 */
import { createServer, type ServerResponse } from "node:http";

import { caseDetail, caseSummary, EVENT_ID, LLM, SHOWBACK } from "../test/fixtures.ts";

export const E2E_KEYS = { analyst: "e2e-analyst-key", finops: "e2e-finops-key" } as const;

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

const ROUTES: { pattern: RegExp; role: "analyst" | "finops" | null; body: () => unknown }[] = [
  { pattern: /^\/ops\/showback(\?.*)?$/, role: "finops", body: () => SHOWBACK },
  { pattern: /^\/ops\/llm-costs$/, role: "finops", body: () => LLM },
  { pattern: /^\/ops\/reviews(\?.*)?$/, role: "analyst", body: () => [caseSummary(heldPix())] },
  { pattern: new RegExp(`^/ops/reviews/${EVENT_ID}$`), role: "analyst", body: () => caseDetail(heldPix()) },
];

createServer((request, response) => {
  const key = (request.headers.authorization ?? "").replace(/^Bearer /, "");
  const role = Object.entries(E2E_KEYS).find(([, value]) => value === key)?.[0];
  const url = request.url ?? "/";
  if (url === "/health") return send(response, 200, { status: "ok" });
  if (!role) return send(response, 401, { error: "UNAUTHENTICATED" });
  if (url === "/ops/me") return send(response, 200, { operator_id: `${role}-e2e`, role });
  const route = ROUTES.find((candidate) => candidate.pattern.test(url));
  if (!route) return send(response, 404, { error: "NOT_FOUND" });
  if (route.role && route.role !== role) return send(response, 403, { error: "FORBIDDEN" });
  return send(response, 200, route.body());
}).listen(PORT, "127.0.0.1", () => console.log(`mock ops API on :${PORT}`));
