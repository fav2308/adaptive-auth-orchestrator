import "server-only";

/**
 * Server-side client of the orchestrator's operator API (`/ops`, ADR-0038/0039).
 *
 * The operator key lives only in the server's environment (`AAO_OPERATOR_KEY`): this module is
 * `server-only`, so importing it from a client component fails the build, and the browser never
 * sees the key. The dashboard is a BFF: pages and server actions call the API from here.
 */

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
  post<T>(path: string, body: unknown, idempotencyKey: string): Promise<T>;
}

export function createOpsClient(config: OpsConfig | null, fetchImpl: Fetch = fetch): OpsClient {
  async function call<T>(path: string, init: RequestInit): Promise<T> {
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
          Accept: "application/json",
          Authorization: `Bearer ${config.operatorKey}`,
        },
      });
    } catch {
      throw new OpsError("unavailable");
    }
    if (response.ok) return (await response.json()) as T;
    const code = await errorCode(response);
    if (response.status === 401) throw new OpsError("unauthorized", 401, code);
    if (response.status === 403) throw new OpsError("forbidden", 403, code);
    if (response.status >= 500) throw new OpsError("unavailable", response.status, code);
    throw new OpsError("http", response.status, code);
  }

  return {
    get: (path) => call(path, { method: "GET" }),
    post: (path, body, idempotencyKey) =>
      call(path, {
        method: "POST",
        body: JSON.stringify(body),
        headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
      }),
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
