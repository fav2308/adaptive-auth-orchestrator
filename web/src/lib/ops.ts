import "server-only";

/**
 * Server-side client of the orchestrator's operator API (`/ops`, ADR-0038/0039).
 *
 * The operator key lives only in the server's environment (`AAO_OPERATOR_KEY`): this module is
 * `server-only`, so importing it from a client component fails the build, and the browser never
 * sees the key. The dashboard is a BFF: pages and server actions call the API from here.
 */

import { apiQuery, type DecisionFilters } from "./decision-filters";
import type {
  AgentCostReport,
  AnalystOverview,
  CaseDetail,
  CaseHistory,
  CaseSummary,
  CostExplorerReport,
  CustomerSearchResult,
  PolicyOverview,
  DecisionPage,
  DecisionTrace,
  FinopsOverview,
  OpsShowback,
} from "./types";

export type OperatorRole = "analyst" | "finops";

export interface OperatorView {
  operator_id: string;
  role: OperatorRole;
}

export type OpsErrorKind = "not_configured" | "unauthorized" | "forbidden" | "unavailable" | "http";

export class OpsError extends Error {
  constructor(
    readonly kind: OpsErrorKind,
    readonly status?: number,
    readonly code?: string,
  ) {
    super(`ops API: ${kind}${status ? ` (${status})` : ""}${code ? ` ${code}` : ""}`);
    this.name = "OpsError";
  }
}

export interface OpsConfig {
  apiUrl: string;
  operatorKey: string;
  timeoutMs: number;
}

const DEFAULT_API_URL = "http://localhost:8000";
const DEFAULT_TIMEOUT_MS = 5000;

/** Read the configuration; `null` when no operator key is set. */
export function opsConfigFrom(env: Record<string, string | undefined>): OpsConfig | null {
  const operatorKey = env.AAO_OPERATOR_KEY?.trim();
  if (!operatorKey) return null;
  const timeout = Number(env.AAO_API_TIMEOUT_MS);
  return {
    apiUrl: (env.AAO_API_URL?.trim() || DEFAULT_API_URL).replace(/\/+$/, ""),
    operatorKey,
    timeoutMs: Number.isFinite(timeout) && timeout > 0 ? timeout : DEFAULT_TIMEOUT_MS,
  };
}

type Fetch = typeof fetch;

export interface OpsClient {
  get<T>(path: string): Promise<T>;
  /** A non-JSON body (CSV export), with its content type. */
  getText(path: string): Promise<{ body: string; contentType: string }>;
  /** Without an idempotency key only for a read sent in the body (a CPF never goes in a URL). */
  post<T>(path: string, body: unknown, idempotencyKey?: string): Promise<T>;
}

export function createOpsClient(config: OpsConfig | null, fetchImpl: Fetch = fetch): OpsClient {
  async function call(path: string, init: RequestInit, accept: string): Promise<Response> {
    if (config === null) throw new OpsError("not_configured");
    if (!path.startsWith("/ops/")) throw new Error(`not an operator route: ${path}`);
    let response: Response;
    try {
      response = await fetchImpl(`${config.apiUrl}${path}`, {
        ...init,
        cache: "no-store",
        signal: AbortSignal.timeout(config.timeoutMs),
        headers: {
          ...(init.headers as Record<string, string> | undefined),
          Accept: accept,
          Authorization: `Bearer ${config.operatorKey}`,
        },
      });
    } catch {
      throw new OpsError("unavailable");
    }
    if (response.ok) return response;
    const code = await errorCode(response);
    if (response.status === 401) throw new OpsError("unauthorized", 401, code);
    if (response.status === 403) throw new OpsError("forbidden", 403, code);
    if (response.status >= 500) throw new OpsError("unavailable", response.status, code);
    throw new OpsError("http", response.status, code);
  }

  const json = "application/json";
  return {
    get: async (path) => (await call(path, { method: "GET" }, json)).json(),
    getText: async (path) => {
      const response = await call(path, { method: "GET" }, "text/csv, text/plain");
      return {
        body: await response.text(),
        contentType: response.headers.get("content-type") ?? "text/plain; charset=utf-8",
      };
    },
    post: async (path, body, idempotencyKey) =>
      (
        await call(
          path,
          {
            method: "POST",
            body: JSON.stringify(body),
            headers: {
              "Content-Type": json,
              ...(idempotencyKey === undefined ? {} : { "Idempotency-Key": idempotencyKey }),
            },
          },
          json,
        )
      ).json(),
  };
}

async function errorCode(response: Response): Promise<string | undefined> {
  try {
    const body = (await response.json()) as { error?: unknown };
    return typeof body.error === "string" ? body.error : undefined;
  } catch {
    return undefined;
  }
}

/** The client configured from this server's environment. */
export function opsClient(): OpsClient {
  return createOpsClient(opsConfigFrom(process.env));
}

/** Who this dashboard acts as, and with which role. */
export function getOperator(client: OpsClient = opsClient()): Promise<OperatorView> {
  return client.get<OperatorView>("/ops/me");
}

/** Spend of every cost center in a month (`undefined`: the current month). Role ``finops``. */
export function getShowback(
  period: string | undefined,
  client: OpsClient = opsClient(),
): Promise<OpsShowback> {
  const query = period ? `?period=${encodeURIComponent(period)}` : "";
  return client.get<OpsShowback>(`/ops/showback${query}`);
}

/** LLM cost by agent over the recent agent runs. Role ``finops``. */
export function getLlmCosts(client: OpsClient = opsClient()): Promise<AgentCostReport> {
  return client.get<AgentCostReport>("/ops/llm-costs");
}

export type OpsResult<T> = { ok: true; value: T } | { ok: false; kind: OpsErrorKind };

/** Settle an API call into a value or an explained error kind; other errors propagate. */
export async function attempt<T>(call: Promise<T>): Promise<OpsResult<T>> {
  try {
    return { ok: true, value: await call };
  } catch (error) {
    if (error instanceof OpsError) return { ok: false, kind: error.kind };
    throw error;
  }
}

/** Cases waiting for a verdict, live deadlines first. Role ``analyst``. */
export function getReviewQueue(client: OpsClient = opsClient()): Promise<CaseSummary[]> {
  return client.get<CaseSummary[]>("/ops/reviews?limit=200");
}

/** One pending case with its decision facts. Role ``analyst``. */
export function getCase(eventId: string, client: OpsClient = opsClient()): Promise<CaseDetail> {
  return client.get<CaseDetail>(`/ops/reviews/${encodeURIComponent(eventId)}`);
}

/**
 * A customer's decisions by CPF, or a case by its id (ADR-0051). Role ``analyst``. The CPF goes
 * in the body, never in the URL, and comes back masked; a CPF search is audited by the API.
 */
export function searchCustomer(
  query: string,
  limit: number,
  client: OpsClient = opsClient(),
): Promise<CustomerSearchResult> {
  return client.post<CustomerSearchResult>("/ops/search", { query, limit });
}

/** The earlier decisions of a pending case's customer, most recent first. Role ``analyst``. */
export function getCaseHistory(
  eventId: string,
  client: OpsClient = opsClient(),
  limit = 20,
): Promise<CaseHistory> {
  return client.get<CaseHistory>(
    `/ops/reviews/${encodeURIComponent(eventId)}/history?limit=${limit}`,
  );
}

export const DECISIONS_PAGE = 50;

/** Decisions matching the filters, most recent first. Roles ``analyst`` and ``finops``. */
export function getDecisions(
  filters: DecisionFilters,
  client: OpsClient = opsClient(),
  now: Date = new Date(),
): Promise<DecisionPage> {
  return client.get<DecisionPage>(`/ops/decisions${apiQuery(filters, now, DECISIONS_PAGE)}`);
}

/** One decision stage by stage, with time and cost. Roles ``analyst`` and ``finops``. */
export function getDecisionTrace(
  eventId: string,
  client: OpsClient = opsClient(),
): Promise<DecisionTrace> {
  return client.get<DecisionTrace>(`/ops/decisions/${encodeURIComponent(eventId)}/trace`);
}

/** Queue health, verdicts and agreement with the agent over the last `days`. Role ``analyst``. */
export function getAnalystOverview(
  days = 7,
  client: OpsClient = opsClient(),
): Promise<AnalystOverview> {
  return client.get<AnalystOverview>(`/ops/overview/analyst?days=${days}`);
}

/** Spend, burn rate and the North Star of a month (`undefined`: now). Role ``finops``. */
export function getFinopsOverview(
  period: string | undefined,
  client: OpsClient = opsClient(),
): Promise<FinopsOverview> {
  const query = period ? `?period=${encodeURIComponent(period)}` : "";
  return client.get<FinopsOverview>(`/ops/overview/finops${query}`);
}

/** A month day by day: per category, per cost center with its forecast, per item. ``finops``. */
export function getCostExplorer(
  period: string | undefined,
  client: OpsClient = opsClient(),
): Promise<CostExplorerReport> {
  const query = period ? `?period=${encodeURIComponent(period)}` : "";
  return client.get<CostExplorerReport>(`/ops/costs${query}`);
}

/** The active and shadow policies with the security floors, read-only (ADR-0048). Both roles. */
export function getPolicies(client: OpsClient = opsClient()): Promise<PolicyOverview> {
  return client.get<PolicyOverview>("/ops/policies");
}
