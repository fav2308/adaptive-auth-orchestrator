/**
 * Pix end to end against the bank backend (pix.md), with no React in it.
 *
 * - **One Idempotency-Key per confirm** (PIX-12): the action is built once, with its
 *   `app_signals`, when the person taps "Enviar Pix", and every retry of that send (no answer,
 *   a timeout, "still running") resends the same key and the same bytes. A changed draft or an
 *   answered send starts a new action.
 * - **Never a second Pix by accident.** Unlike login (ADR-0052, 5.6 notes), a Pix retry never
 *   swaps its key on its own because the signals went stale: if the first try ran and only its
 *   answer was lost, a new key would send the money twice. Signals are dropped only after the
 *   bank answers `422 INVALID_APP_SIGNALS`: the bank records only successes, so that answer
 *   proves the key booked nothing, and one resend without signals under a new key is safe.
 * - Challenge answers go through the challenge relay with the session (no flow token).
 */
import type { BankClient } from '../api/client';
import { BankApiError, isApiError } from '../api/errors';
import { createAction, type UserAction } from '../api/idempotency';
import type {
  ActionResult,
  Challenge,
  ChallengeStatus,
  Money,
  Operation,
  PixBody,
  Recipient,
  WhyCategory,
} from '../api/types';
import { periodAt, type Period } from '../pix/period';
import type { AppSignalsBuilder, DemoScenario } from '../signals/appSignals';

/**
 * PIX-24 variants: A deny by score or floor; B protection mode, or no decision at all (the bank
 * could not reach the orchestrator); C challenge failed or expired, or the review said no;
 * D the review ran out of time. `limit` and `funds`: the money no longer fit at booking.
 */
export type PixDeniedVariant = 'a' | 'b' | 'c' | 'd' | 'limit' | 'funds';

export type PixOutcome =
  | { kind: 'sent'; operation: Operation; released: boolean }
  | { kind: 'challenge'; challenge: Challenge; operation: Operation | null }
  | {
      kind: 'denied';
      variant: PixDeniedVariant;
      why: WhyCategory | null;
      operation: Operation | null;
    }
  | { kind: 'held'; operation: Operation; why: WhyCategory | null }
  /** 422 PIX_LIMIT_EXCEEDED before any decision: above the limit of this period. */
  | { kind: 'over_limit'; period: Period }
  /** 422 INSUFFICIENT_FUNDS before any decision. */
  | { kind: 'insufficient_funds' }
  /** No answer (network, timeout, still running): retry with the same key. */
  | { kind: 'unconfirmed' }
  /** The challenge relay could not reach the orchestrator (503): retry the same answer. */
  | { kind: 'unavailable' }
  | { kind: 'error'; error: unknown };

export type LookupResult =
  | { kind: 'found'; key: string; recipient: Recipient }
  | { kind: 'not_found' }
  | { kind: 'error'; error: unknown };

export interface PixDraft {
  key: string;
  recipient: Recipient;
  amount: Money | null;
}

export interface RecentRecipient {
  key: string;
  recipient: Recipient;
}

export interface PixFlowDeps {
  client: BankClient;
  uuid: () => string;
  signals: AppSignalsBuilder;
  /** The bank's clock as the phone best knows it (the limit period). */
  now?: () => number;
}

const invalid = (): PixOutcome => ({ kind: 'error', error: new BankApiError('invalid_response') });

/** Which PIX-24 variant a denied Pix shows. */
export function deniedVariant(
  operation: Operation | null,
  why: WhyCategory | null,
  challengeStatus?: ChallengeStatus,
): PixDeniedVariant {
  switch (operation?.result) {
    case 'insufficient_funds':
      return 'funds';
    case 'limit_exceeded':
      return 'limit';
    case 'expired':
      return 'd';
    case 'denied':
    case 'not_reviewed':
      return 'c';
  }
  if (challengeStatus === 'failed' || challengeStatus === 'expired') return 'c';
  // No decision (the bank could not reach the orchestrator) also comes as protection mode.
  if (why === 'protection_mode') return 'b';
  return 'a';
}

/** The ActionResult of a Pix (the send or its challenge relay) as a screen outcome. */
export function pixOutcome(result: ActionResult): PixOutcome {
  const operation = result.operation ?? null;
  const why = result.why_category ?? null;
  switch (result.status) {
    case 'completed':
      return operation ? { kind: 'sent', operation, released: false } : invalid();
    case 'challenge_required':
      return result.challenge
        ? { kind: 'challenge', challenge: result.challenge, operation }
        : invalid();
    case 'denied':
      return {
        kind: 'denied',
        variant: deniedVariant(operation, why, result.challenge?.status),
        why,
        operation,
      };
    case 'in_review':
      return operation ? { kind: 'held', operation, why } : invalid();
    default:
      // An unknown status is no decision: never shown as sent.
      return invalid();
  }
}

/** A polled operation's final state, or null while it is still open. */
export function finalOutcome(operation: Operation): PixOutcome | null {
  if (operation.status === 'completed') {
    return { kind: 'sent', operation, released: operation.result === 'released' };
  }
  if (operation.status === 'denied') {
    return { kind: 'denied', variant: deniedVariant(operation, null), why: null, operation };
  }
  return null;
}

const RECENTS_MAX = 5;

export class PixFlow {
  private draftValue: PixDraft | null = null;
  /** The send of the current draft, once confirmed: retries reuse it (same key, same body). */
  private pending: (() => Promise<ActionResult>) | null = null;
  /** The last challenge relay call, for "Tentar de novo" with the same key. */
  private last: (() => Promise<PixOutcome>) | null = null;
  private recentList: RecentRecipient[] = [];

  constructor(private readonly deps: PixFlowDeps) {}

  get draft(): PixDraft | null {
    return this.draftValue;
  }

  /** Whether the next confirm resends a send that got no answer (same key). */
  get awaitingAnswer(): boolean {
    return this.pending !== null;
  }

  /** Recipients of this app session (memory only; never the phone's contacts, Q-P5). */
  get recents(): readonly RecentRecipient[] {
    return this.recentList;
  }

  /** A new Pix: forget the draft (an unanswered send stays only with its own draft). */
  start(): void {
    this.draftValue = null;
    this.pending = null;
    this.last = null;
  }

  choose(key: string, recipient: Recipient): void {
    this.draftValue = { key, recipient, amount: null };
    this.pending = null;
  }

  setAmount(amount: Money): void {
    if (!this.draftValue) return;
    if (this.draftValue.amount !== amount) this.pending = null;
    this.draftValue = { ...this.draftValue, amount };
  }

  /** PIX-02: the masked recipient of a normalised key. */
  async lookup(key: string): Promise<LookupResult> {
    try {
      return { kind: 'found', key, recipient: await this.deps.client.lookupKey(key) };
    } catch (error) {
      if (isApiError(error, 'INVALID_PIX_KEY') || (error as BankApiError)?.status === 404) {
        return { kind: 'not_found' };
      }
      return { kind: 'error', error };
    }
  }

  /** PIX-12 "Enviar Pix" (and its retries): one `pix` decision. */
  async confirm(): Promise<PixOutcome> {
    const draft = this.draftValue;
    if (!draft?.amount) return invalid();
    if (!this.pending) this.pending = await this.prepare(draft.key, draft.amount);
    try {
      const outcome = pixOutcome(await this.pending());
      this.pending = null;
      if (outcome.kind !== 'error') this.remember(draft);
      return outcome;
    } catch (error) {
      return this.sendError(error);
    }
  }

  /**
   * One Pix outside the screens (the demo panel's `pix_burst`): the same send path, its own
   * key, tagged with the scenario whatever the panel shows meanwhile.
   */
  async sendOnce(key: string, amount: Money, scenario?: DemoScenario): Promise<ActionResult> {
    const send = await this.prepare(key, amount, scenario);
    return send();
  }

  private async prepare(
    key: string,
    amount: Money,
    scenario?: DemoScenario,
  ): Promise<() => Promise<ActionResult>> {
    const signals = await this.deps.signals.build('pix', scenario ? { id: scenario } : undefined);
    const body: PixBody = { key, amount_brl: amount, ...(signals ? { app_signals: signals } : {}) };
    let current: UserAction<PixBody> = createAction(body, this.deps.uuid);
    return async () => {
      try {
        return await this.deps.client.pix(current);
      } catch (error) {
        if (!isApiError(error, 'INVALID_APP_SIGNALS') || !current.body.app_signals) throw error;
        // The bank records only successes: this key booked nothing, so a new one is safe.
        const rest: PixBody = { key: current.body.key, amount_brl: current.body.amount_brl };
        current = createAction(rest, this.deps.uuid);
        return this.deps.client.pix(current);
      }
    };
  }

  private sendError(error: unknown): PixOutcome {
    if (isApiError(error, 'PIX_LIMIT_EXCEEDED')) {
      this.pending = null;
      return { kind: 'over_limit', period: periodAt((this.deps.now ?? Date.now)()) };
    }
    if (isApiError(error, 'INSUFFICIENT_FUNDS')) {
      this.pending = null;
      return { kind: 'insufficient_funds' };
    }
    if (mayHaveRun(error)) return { kind: 'unconfirmed' }; // keep the key for the retry
    this.pending = null;
    return { kind: 'error', error };
  }

  private remember(draft: PixDraft): void {
    this.recentList = [
      { key: draft.key, recipient: draft.recipient },
      ...this.recentList.filter((r) => r.key !== draft.key),
    ].slice(0, RECENTS_MAX);
  }

  // --- challenge relay (session) -------------------------------------------------------

  dispatch(challenge: Challenge): Promise<PixOutcome> {
    const action = createAction({} as Record<string, never>, this.deps.uuid);
    return this.relay(() => this.deps.client.dispatch(challenge.challenge_id, action, null));
  }

  attempt(challenge: Challenge, answer: string): Promise<PixOutcome> {
    const action = createAction({ factor: challenge.factor, answer }, this.deps.uuid);
    return this.relay(() => this.deps.client.attempt(challenge.challenge_id, action, null));
  }

  /** Resend the last relay call with the same key and body. */
  async retryLast(): Promise<PixOutcome> {
    return this.last ? this.last() : invalid();
  }

  private relay(call: () => Promise<ActionResult>): Promise<PixOutcome> {
    const run = async (): Promise<PixOutcome> => {
      let outcome: PixOutcome;
      try {
        outcome = pixOutcome(await call());
      } catch (error) {
        outcome = relayError(error);
      }
      // The answer (an OTP code, a capture id) is kept only while a retry may need it.
      if (outcome.kind !== 'unavailable' && outcome.kind !== 'unconfirmed') this.last = null;
      return outcome;
    };
    this.last = run;
    return run();
  }

  /** A held Pix as it is now (GET /v1/pix/{id}). */
  refresh(operationId: string): Promise<Operation> {
    return this.deps.client.pixOperation(operationId);
  }
}

/** The request may have run at the bank: only the same key may be sent again. */
function mayHaveRun(error: unknown): boolean {
  if (!(error instanceof BankApiError)) return false;
  if (error.retryable || error.kind === 'invalid_response') return true;
  return error.kind === 'http' && error.status !== null && error.status >= 500;
}

function relayError(error: unknown): PixOutcome {
  if (isApiError(error, 'ORCHESTRATOR_UNAVAILABLE')) return { kind: 'unavailable' };
  if (
    isApiError(error, 'CHALLENGE_EXPIRED') ||
    isApiError(error, 'CHALLENGE_CLOSED') ||
    isApiError(error, 'CHALLENGE_NOT_FOUND') ||
    isApiError(error, 'CHALLENGE_MAX_ATTEMPTS') ||
    isApiError(error, 'CHALLENGE_NO_FACTOR_AVAILABLE')
  ) {
    return { kind: 'denied', variant: 'c', why: null, operation: null };
  }
  if (mayHaveRun(error)) return { kind: 'unconfirmed' };
  return { kind: 'error', error };
}
