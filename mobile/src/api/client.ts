/**
 * The app's only network peer: the bank backend (never the orchestrator, never an API key).
 * Typed from bank/README. Every state-changing call carries the action's Idempotency-Key and
 * is retried with the same key and body on a network error, a timeout or "still running".
 */
import { BankApiError } from './errors';
import type { UserAction } from './idempotency';
import type { SessionManager } from './session';
import type {
  ActionResult,
  AttemptBody,
  BankErrorBody,
  BindBody,
  Challenge,
  CustomerCard,
  DemoEvent,
  DemoStatus,
  LoginBody,
  Devices,
  LoginLine,
  Me,
  OpenAccountBody,
  Operation,
  PixBody,
  PixLimits,
  Recipient,
  Statement,
} from './types';

export interface BankClientOptions {
  baseUrl: string;
  session: SessionManager;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
  /** Attempts per call for retryable failures (same key, same body). */
  maxAttempts?: number;
  backoffMs?: (attempt: number) => number;
  sleep?: (ms: number) => Promise<void>;
  /** The phone's clock (tests); the bank's `Date` header is compared with it. */
  clock?: () => number;
}

/** Below this the phone's clock is taken as right (the `Date` header has 1 s resolution). */
export const CLOCK_SKEW_TOLERANCE_MS = 2000;

type Auth = { kind: 'none' } | { kind: 'session' } | { kind: 'bearer'; token: string };

interface Request {
  method: 'GET' | 'POST' | 'PUT';
  path: string;
  auth: Auth;
  action?: UserAction<unknown>;
  /** A read sent as POST (no state change, so no Idempotency-Key). */
  body?: unknown;
  /** A 404 answers null instead of an error (demo-only endpoints). */
  nullOn404?: boolean;
  noContent?: boolean;
}

const defaultSleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export class BankClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;
  private readonly maxAttempts: number;
  private readonly backoffMs: (attempt: number) => number;
  private readonly sleep: (ms: number) => Promise<void>;
  readonly session: SessionManager;
  private readonly clock: () => number;
  private offsetMs = 0;

  constructor(options: BankClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '');
    this.session = options.session;
    this.fetchImpl = options.fetchImpl ?? ((...args) => fetch(...args));
    this.timeoutMs = options.timeoutMs ?? 15000;
    this.maxAttempts = Math.max(1, options.maxAttempts ?? 3);
    this.backoffMs = options.backoffMs ?? ((attempt) => 400 * 2 ** (attempt - 1));
    this.sleep = options.sleep ?? defaultSleep;
    this.clock = options.clock ?? Date.now;
  }

  /**
   * How far the bank's clock is ahead of the phone's (ms), from the last `Date` header; 0 while
   * unknown or within the tolerance. `collected_at` is stamped with it, so a skewed phone clock
   * does not make the bank refuse the signals.
   */
  get serverOffsetMs(): number {
    return this.offsetMs;
  }

  private observeDate(response: Response, sentAt: number) {
    const header = response.headers?.get?.('Date');
    const server = header ? Date.parse(header) : NaN;
    if (Number.isNaN(server)) return;
    const local = (sentAt + this.clock()) / 2;
    // The header is truncated to the second: its middle is the best guess.
    const offset = server + 500 - local;
    this.offsetMs = Math.abs(offset) > CLOCK_SKEW_TOLERANCE_MS ? Math.round(offset) : 0;
  }

  // --- access ------------------------------------------------------------------------

  /** Demo mode only: the login picker. */
  customers(): Promise<CustomerCard[] | null> {
    return this.call({
      method: 'GET',
      path: '/v1/customers',
      auth: { kind: 'none' },
      nullOn404: true,
    });
  }

  /** Demo mode only: OTP code, synthetic face captures, scenarios. null outside demo mode. */
  demo(): Promise<DemoStatus | null> {
    return this.call({ method: 'GET', path: '/v1/demo', auth: { kind: 'none' }, nullOn404: true });
  }

  /** Demo mode only: this customer's last decisions (the panel's log). null outside demo mode. */
  demoEvents(): Promise<DemoEvent[] | null> {
    return this.call({
      method: 'GET',
      path: '/v1/demo/events',
      auth: { kind: 'session' },
      nullOn404: true,
    });
  }

  /** Account opening: one `profile_change` decision (onboarding screens come later). */
  openAccount(action: UserAction<OpenAccountBody>): Promise<ActionResult> {
    return this.call({
      method: 'POST',
      path: '/v1/onboarding/accounts',
      auth: { kind: 'none' },
      action,
    });
  }

  login(action: UserAction<LoginBody>): Promise<ActionResult> {
    return this.call({ method: 'POST', path: '/v1/sessions', auth: { kind: 'none' }, action });
  }

  bind(action: UserAction<BindBody>): Promise<ActionResult> {
    return this.call({ method: 'POST', path: '/v1/bindings', auth: { kind: 'none' }, action });
  }

  async logout(action: UserAction<Record<string, never>>): Promise<void> {
    await this.call({
      method: 'POST',
      path: '/v1/sessions/logout',
      auth: { kind: 'session' },
      action,
      noContent: true,
    });
  }

  // --- challenges (session or the action's flow token) --------------------------------

  challenge(id: string, flowToken: string | null): Promise<Challenge> {
    return this.call({
      method: 'GET',
      path: `/v1/challenges/${encodeURIComponent(id)}`,
      auth: authFor(flowToken),
    });
  }

  dispatch(
    id: string,
    action: UserAction<Record<string, never>>,
    flowToken: string | null,
  ): Promise<ActionResult> {
    return this.call({
      method: 'POST',
      path: `/v1/challenges/${encodeURIComponent(id)}/dispatch`,
      auth: authFor(flowToken),
      action,
    });
  }

  attempt(
    id: string,
    action: UserAction<AttemptBody>,
    flowToken: string | null,
  ): Promise<ActionResult> {
    return this.call({
      method: 'POST',
      path: `/v1/challenges/${encodeURIComponent(id)}/attempts`,
      auth: authFor(flowToken),
      action,
    });
  }

  // --- account -----------------------------------------------------------------------

  me(): Promise<Me> {
    return this.call({ method: 'GET', path: '/v1/me', auth: { kind: 'session' } });
  }

  /** Ledger lines and recent operations (held amounts included). */
  statement(): Promise<Statement> {
    return this.call({ method: 'GET', path: '/v1/me/statement', auth: { kind: 'session' } });
  }

  // --- Pix ---------------------------------------------------------------------------

  /** The SYNTHETIC recipient of a key, masked. A read: POST only keeps the key out of URLs. */
  lookupKey(key: string): Promise<Recipient> {
    return this.call({
      method: 'POST',
      path: '/v1/pix/keys/lookup',
      auth: { kind: 'session' },
      body: { key },
    });
  }

  /** Send a Pix: one `pix` decision. */
  pix(action: UserAction<PixBody>): Promise<ActionResult> {
    return this.call({ method: 'POST', path: '/v1/pix', auth: { kind: 'session' }, action });
  }

  /** A Pix's state; while held, the bank reads its review from the orchestrator. */
  pixOperation(operationId: string): Promise<Operation> {
    return this.call({
      method: 'GET',
      path: `/v1/pix/${encodeURIComponent(operationId)}`,
      auth: { kind: 'session' },
    });
  }

  // --- security center ---------------------------------------------------------------

  devices(): Promise<Devices> {
    return this.call({ method: 'GET', path: '/v1/security/devices', auth: { kind: 'session' } });
  }

  logins(): Promise<LoginLine[]> {
    return this.call({ method: 'GET', path: '/v1/security/logins', auth: { kind: 'session' } });
  }

  pixLimits(): Promise<PixLimits> {
    return this.call({
      method: 'GET',
      path: '/v1/security/pix-limits',
      auth: { kind: 'session' },
    });
  }

  // --- transport ---------------------------------------------------------------------

  private async call<T>(request: Request): Promise<T> {
    let attempt = 1;
    for (;;) {
      try {
        return await this.once<T>(request);
      } catch (error) {
        const retry =
          error instanceof BankApiError && error.retryable && attempt < this.maxAttempts;
        if (!retry) throw error;
        await this.sleep(this.backoffMs(attempt));
        attempt += 1;
      }
    }
  }

  private async once<T>(request: Request): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    const usesSession = request.auth.kind === 'session';
    if (request.auth.kind === 'session') {
      const live = this.session.current;
      if (!live) throw new BankApiError('http', 401, 'SESSION_EXPIRED');
      headers.Authorization = `Bearer ${live.token}`;
    } else if (request.auth.kind === 'bearer') {
      headers.Authorization = `Bearer ${request.auth.token}`;
    }
    if (request.action) {
      headers['Idempotency-Key'] = request.action.key;
      headers['Content-Type'] = 'application/json';
    } else if (request.body !== undefined) {
      headers['Content-Type'] = 'application/json';
    }

    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, this.timeoutMs);
    let response: Response;
    const sentAt = this.clock();
    try {
      response = await this.fetchImpl(`${this.baseUrl}${request.path}`, {
        method: request.method,
        headers,
        body: request.action
          ? request.action.json
          : request.body !== undefined
            ? JSON.stringify(request.body)
            : undefined,
        signal: controller.signal,
      });
    } catch {
      throw new BankApiError(timedOut ? 'timeout' : 'network');
    } finally {
      clearTimeout(timer);
    }

    this.observeDate(response, sentAt);
    if (response.ok) {
      if (usesSession) this.session.touch();
      if (request.noContent || response.status === 204) return undefined as T;
      try {
        return (await response.json()) as T;
      } catch {
        throw new BankApiError('invalid_response', response.status);
      }
    }
    if (response.status === 404 && request.nullOn404) return null as T;

    const body = await readErrorBody(response);
    const error = new BankApiError('http', response.status, body?.error ?? null, body);
    if (usesSession && response.status === 401) {
      this.session.end(error.code === 'SESSION_EXPIRED' ? 'expired' : 'unauthenticated');
    }
    throw error;
  }
}

function authFor(flowToken: string | null): Auth {
  return flowToken ? { kind: 'bearer', token: flowToken } : { kind: 'session' };
}

async function readErrorBody(response: Response): Promise<BankErrorBody | null> {
  try {
    const parsed: unknown = await response.json();
    if (
      typeof parsed === 'object' &&
      parsed !== null &&
      typeof (parsed as BankErrorBody).error === 'string'
    ) {
      return parsed as BankErrorBody;
    }
  } catch {
    // not JSON (a proxy page, an empty 502): no code
  }
  return null;
}
