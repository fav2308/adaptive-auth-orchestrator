/**
 * Login end to end against the bank backend (login.md, challenges.md), with no React in it.
 * Every user action gets its own Idempotency-Key; `retryLast` resends the last action with the
 * same key and body (the 503 screen's "Tentar de novo", a network error).
 */
import type { BankClient } from '../api/client';
import { BankApiError, isApiError } from '../api/errors';
import { createAction, type UserAction } from '../api/idempotency';
import type { ActiveSession } from '../api/session';
import type {
  ActionResult,
  BindBody,
  BoundDevice,
  Challenge,
  LoginBody,
  OpenAccountBody,
  WhyCategory,
} from '../api/types';
import type { DeviceCredential } from '../device/credential';
import type { AppSignalsBuilder, AppSignalsV1, SignalFlow } from '../signals/appSignals';

/** Signals older than this are dropped on a retry (the bank refuses them past 5 minutes). */
export const SIGNALS_STALE_MS = 4.5 * 60 * 1000;

export type Origin = 'login' | 'binding';

export type DeniedVariant = 'login' | 'challenge_failed' | 'challenge_expired';

export type FlowOutcome =
  | { kind: 'home'; session: ActiveSession; origin: Origin }
  | { kind: 'challenge'; challenge: Challenge; flowToken: string | null; origin: Origin }
  | { kind: 'denied'; variant: DeniedVariant; why: WhyCategory | null }
  | { kind: 'review' }
  | { kind: 'needs_binding' }
  | { kind: 'replace_device'; devices: BoundDevice[] }
  | { kind: 'unavailable' }
  | { kind: 'error'; error: unknown };

export interface AuthFlowDeps {
  client: BankClient;
  credential: DeviceCredential;
  uuid: () => string;
  signals: AppSignalsBuilder;
  /** The bank's clock as the phone best knows it (for the age of the signals). */
  now?: () => number;
  /** Called with a new session, to remember the account on this install. */
  onSession?: (session: ActiveSession) => void | Promise<void>;
}

/** Which kind of call the last action was (a screen applies a retried outcome by it). */
export type ActionKind = 'login' | 'bind' | 'open_account' | 'dispatch' | 'attempt';

/** Outcomes that end the flow: the last action (it may hold the password) is forgotten. */
const FINAL: ReadonlySet<FlowOutcome['kind']> = new Set(['home', 'denied', 'review']);

export class AuthFlow {
  private last: { kind: ActionKind; run: () => Promise<FlowOutcome> } | null = null;

  constructor(private readonly deps: AuthFlowDeps) {}

  /** Re-run the last action with the same Idempotency-Key and body. */
  async retryLast(): Promise<FlowOutcome> {
    if (!this.last) return { kind: 'error', error: new BankApiError('invalid_response') };
    return this.settle(await this.last.run());
  }

  get canRetry(): boolean {
    return this.last !== null;
  }

  get lastKind(): ActionKind | null {
    return this.last?.kind ?? null;
  }

  private async begin(kind: ActionKind, run: () => Promise<FlowOutcome>): Promise<FlowOutcome> {
    this.last = { kind, run };
    return this.settle(await run());
  }

  private settle(outcome: FlowOutcome): FlowOutcome {
    if (FINAL.has(outcome.kind)) this.last = null;
    return outcome;
  }

  async login(handle: string, password: string): Promise<FlowOutcome> {
    const body: LoginBody = {
      handle,
      password,
      install_id: this.deps.credential.installId,
      device_secret_sha256: this.deps.credential.deviceSecretSha256,
      ...(await this.signals('login')),
    };
    const call = (a: UserAction<LoginBody>) => this.deps.client.login(a);
    const run = async (
      send: () => Promise<ActionResult>,
      relogged: boolean,
    ): Promise<FlowOutcome> => {
      try {
        return await this.fromResult(await send(), 'login');
      } catch (error) {
        // A replayed login whose session has since ended: log in again with a new key, once.
        if (isApiError(error, 'SESSION_EXPIRED') && !relogged) {
          const fresh = this.signalled(body, call);
          this.last = { kind: 'login', run: () => run(fresh, true) };
          return run(fresh, true);
        }
        return this.fromError(error);
      }
    };
    const send = this.signalled(body, call);
    return this.begin('login', () => run(send, false));
  }

  async bind(handle: string, password: string, replaceBindingId?: string): Promise<FlowOutcome> {
    const body: BindBody = {
      handle,
      password,
      install_id: this.deps.credential.installId,
      device_secret: this.deps.credential.deviceSecret,
      ...(replaceBindingId ? { replace_binding_id: replaceBindingId } : {}),
      ...(await this.signals('binding')),
    };
    const send = this.signalled(body, (a) => this.deps.client.bind(a));
    return this.begin('bind', () =>
      this.guard(async () => this.fromResult(await send(), 'binding')),
    );
  }

  /**
   * Open an account with a SYNTHETIC identity and bind this install: one `profile_change`
   * decision with the onboarding signals (no typing: the password does not exist yet). The
   * onboarding screens are not built yet; the call is ready for them.
   */
  async openAccount(identityId: string): Promise<FlowOutcome> {
    const body: OpenAccountBody = {
      identity_id: identityId,
      install_id: this.deps.credential.installId,
      device_secret: this.deps.credential.deviceSecret,
      ...(await this.signals('onboarding')),
    };
    const send = this.signalled(body, (a) => this.deps.client.openAccount(a));
    return this.begin('open_account', () =>
      this.guard(async () => this.fromResult(await send(), 'binding')),
    );
  }

  /** Send (or resend) the OTP. Answers the challenge as it is now. */
  async dispatch(challenge: Challenge, flowToken: string | null, origin: Origin) {
    const action = createAction({} as Record<string, never>, this.deps.uuid);
    return this.begin('dispatch', () =>
      this.guard(async () =>
        this.fromResult(
          await this.deps.client.dispatch(challenge.challenge_id, action, flowToken),
          origin,
          flowToken,
        ),
      ),
    );
  }

  async attempt(challenge: Challenge, flowToken: string | null, origin: Origin, answer: string) {
    const action = createAction({ factor: challenge.factor, answer }, this.deps.uuid);
    return this.begin('attempt', () =>
      this.guard(async () =>
        this.fromResult(
          await this.deps.client.attempt(challenge.challenge_id, action, flowToken),
          origin,
          flowToken,
        ),
      ),
    );
  }

  /**
   * One action that may carry `app_signals`. Bad or stale signals never fail the request
   * (ADR-0052 §5): a 422 INVALID_APP_SIGNALS is sent once more without them, and a retry (the
   * 503 screen) whose signals went stale drops them; both under a new Idempotency-Key, since
   * the body changes. Otherwise a retry resends the same key and body.
   */
  private signalled<B extends { app_signals?: AppSignalsV1 }>(
    body: B,
    call: (action: UserAction<B>) => Promise<ActionResult>,
  ): () => Promise<ActionResult> {
    let current = createAction(body, this.deps.uuid);
    const withoutSignals = () => {
      const rest = { ...current.body };
      delete rest.app_signals;
      current = createAction(rest, this.deps.uuid);
    };
    return async () => {
      const signals = current.body.app_signals;
      if (signals && this.stale(signals)) withoutSignals();
      try {
        return await call(current);
      } catch (error) {
        if (!isApiError(error, 'INVALID_APP_SIGNALS') || !current.body.app_signals) throw error;
        withoutSignals();
        return call(current);
      }
    };
  }

  private stale(signals: AppSignalsV1): boolean {
    const at = Date.parse(signals.collected_at);
    const now = (this.deps.now ?? Date.now)();
    return !(at >= now - SIGNALS_STALE_MS);
  }

  private async guard(call: () => Promise<FlowOutcome>): Promise<FlowOutcome> {
    try {
      return await call();
    } catch (error) {
      return this.fromError(error);
    }
  }

  /** Log out at the bank (idempotent) and end the session here whatever the answer. */
  async signOut(): Promise<void> {
    this.last = null;
    const action = createAction({} as Record<string, never>, this.deps.uuid);
    try {
      if (this.deps.client.session.current) await this.deps.client.logout(action);
    } catch {
      // Ending it here is enough: the bank's idle timeout ends it there too.
    }
    this.deps.client.session.end('logout');
  }

  private async signals(flow: SignalFlow) {
    const built = await this.deps.signals.build(flow);
    return built ? { app_signals: built } : {};
  }

  private async fromResult(
    result: ActionResult,
    origin: Origin,
    flowToken: string | null = null,
  ): Promise<FlowOutcome> {
    switch (result.status) {
      case 'completed': {
        if (!result.session) return { kind: 'error', error: new BankApiError('invalid_response') };
        const session = this.deps.client.session.start(result.session);
        await this.deps.onSession?.(session);
        return { kind: 'home', session, origin };
      }
      case 'challenge_required':
        if (!result.challenge) {
          return { kind: 'error', error: new BankApiError('invalid_response') };
        }
        return {
          kind: 'challenge',
          challenge: result.challenge,
          flowToken: result.flow_token ?? flowToken,
          origin,
        };
      case 'denied': {
        const state = result.challenge?.status;
        const variant: DeniedVariant =
          state === 'expired'
            ? 'challenge_expired'
            : state === 'failed'
              ? 'challenge_failed'
              : 'login';
        return { kind: 'denied', variant, why: result.why_category ?? null };
      }
      case 'in_review':
        return { kind: 'review' };
      default:
        // An unknown status is no decision: never treat it as allowed.
        return { kind: 'error', error: new BankApiError('invalid_response') };
    }
  }

  private fromError(error: unknown): FlowOutcome {
    if (isApiError(error, 'INSTALL_NOT_BOUND')) return { kind: 'needs_binding' };
    if (isApiError(error, 'BINDING_LIMIT_REACHED')) {
      return { kind: 'replace_device', devices: error.boundDevices };
    }
    if (isApiError(error, 'ORCHESTRATOR_UNAVAILABLE')) return { kind: 'unavailable' };
    if (isApiError(error, 'CHALLENGE_EXPIRED')) {
      return { kind: 'denied', variant: 'challenge_expired', why: null };
    }
    if (isApiError(error, 'CHALLENGE_MAX_ATTEMPTS')) {
      return { kind: 'denied', variant: 'challenge_failed', why: null };
    }
    return { kind: 'error', error };
  }
}
