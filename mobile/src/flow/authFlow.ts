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
  WhyCategory,
} from '../api/types';
import type { DeviceCredential } from '../device/credential';
import type { AppSignalsBuilder, SignalFlow } from '../signals/appSignals';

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
  /** Called with a new session, to remember the account on this install. */
  onSession?: (session: ActiveSession) => void | Promise<void>;
}

export class AuthFlow {
  private last: (() => Promise<FlowOutcome>) | null = null;

  constructor(private readonly deps: AuthFlowDeps) {}

  /** Re-run the last action with the same Idempotency-Key and body. */
  async retryLast(): Promise<FlowOutcome> {
    if (!this.last) return { kind: 'error', error: new BankApiError('invalid_response') };
    return this.last();
  }

  get canRetry(): boolean {
    return this.last !== null;
  }

  async login(handle: string, password: string): Promise<FlowOutcome> {
    const body: LoginBody = {
      handle,
      password,
      install_id: this.deps.credential.installId,
      device_secret_sha256: this.deps.credential.deviceSecretSha256,
      ...(await this.signals('login')),
    };
    const run = async (action: UserAction<LoginBody>): Promise<FlowOutcome> => {
      try {
        return await this.fromResult(await this.deps.client.login(action), 'login');
      } catch (error) {
        // A replayed login whose session has since ended: log in again with a new key.
        if (isApiError(error, 'SESSION_EXPIRED')) {
          const fresh = createAction(body, this.deps.uuid);
          this.last = () => run(fresh);
          return this.last();
        }
        return this.fromError(error);
      }
    };
    const action = createAction(body, this.deps.uuid);
    this.last = () => run(action);
    return this.last();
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
    const action = createAction(body, this.deps.uuid);
    this.last = async () => {
      try {
        return await this.fromResult(await this.deps.client.bind(action), 'binding');
      } catch (error) {
        return this.fromError(error);
      }
    };
    return this.last();
  }

  /** Send (or resend) the OTP. Answers the challenge as it is now. */
  async dispatch(challenge: Challenge, flowToken: string | null, origin: Origin) {
    const action = createAction({} as Record<string, never>, this.deps.uuid);
    this.last = async () => {
      try {
        return await this.fromResult(
          await this.deps.client.dispatch(challenge.challenge_id, action, flowToken),
          origin,
          flowToken,
        );
      } catch (error) {
        return this.fromError(error);
      }
    };
    return this.last();
  }

  async attempt(challenge: Challenge, flowToken: string | null, origin: Origin, answer: string) {
    const action = createAction({ factor: challenge.factor, answer }, this.deps.uuid);
    this.last = async () => {
      try {
        return await this.fromResult(
          await this.deps.client.attempt(challenge.challenge_id, action, flowToken),
          origin,
          flowToken,
        );
      } catch (error) {
        return this.fromError(error);
      }
    };
    return this.last();
  }

  /** Log out at the bank (idempotent) and end the session here whatever the answer. */
  async signOut(): Promise<void> {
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
