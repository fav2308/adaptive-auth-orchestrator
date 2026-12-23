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
 * PIX-24 variants: A deny by score (or a floor with other reasons); B protection mode, or no
 * decision at all (the bank could not reach the orchestrator); C challenge failed or expired,
 * or the review said no; D the review ran out of time. `floor`: the security floor was the only
 * reason (5.7 Q9), neutral and without a retry. `limit` and `funds`: the money no longer fit
 * at booking.
 */
export type PixDeniedVariant = 'a' | 'b' | 'c' | 'd' | 'floor' | 'limit' | 'funds';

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
  // Only the routine floor: a retry would be denied again, so no "Tentar de novo" (5.7 Q9).
  if (why === 'security_floor') return 'floor';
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

/** The send of one draft: its Idempotency-Key is fixed when it is made (PIX-12 opens). */
interface PendingSend {
  key: string;
  amount: Money;
  send: () => Promise<ActionResult>;
}

export class PixFlow {
  private draftValue: PixDraft | null = null;
  /** The send of the current draft: every confirm and retry reuses it (same key, same body). */
  private pending: PendingSend | null = null;
  /** The pending send ran and got no answer: it may have booked, so only it may be resent. */
  private unanswered = false;
  /**
   * An unanswered send that a different draft's review took over (5.7 Q11, QA 5.7b M1). It is
   * parked, not dropped, until the new draft's send may have reached the bank: until then the
   * first recipient and amount resume it under its own key.
   */
  private replaced: PendingSend | null = null;
  /** The confirm in flight: a second tap waits for it instead of sending again (QA 5.7 B1). */
  private inflight: Promise<PixOutcome> | null = null;
  /** The send the confirm in flight is making (the review may be closed meanwhile, 5.7b). */
  private inflightSend: PendingSend | null = null;
  /** The last challenge relay call, for "Tentar de novo" with the same key. */
  private last: (() => Promise<PixOutcome>) | null = null;
  private recentList: RecentRecipient[] = [];

  constructor(private readonly deps: PixFlowDeps) {}

  get draft(): PixDraft | null {
    return this.draftValue;
  }

  /** The bank's clock as the phone best knows it (day or night limits). */
  now(): number {
    return (this.deps.now ?? Date.now)();
  }

  /**
   * Whether the current draft's send got no answer: the next confirm resends the same key,
   * and the draft may not change ("Alterar" is blocked) until it is answered.
   */
  get awaitingAnswer(): boolean {
    return this.unanswered && this.pending !== null && this.matches(this.pending);
  }

  /**
   * A different draft (recipient or amount) while an earlier send has no answer: opening its
   * review would replace that send, which may have gone through. The app asks first (5.7 Q11).
   */
  get replacesUnanswered(): boolean {
    const earlier = this.replaced ?? this.inflightSend ?? (this.unanswered ? this.pending : null);
    return earlier !== null && Boolean(this.draftValue?.amount) && !this.matches(earlier);
  }

  /** Recipients of this app session (memory only; never the phone's contacts, Q-P5). */
  get recents(): readonly RecentRecipient[] {
    return this.recentList;
  }

  /**
   * A new Pix: forget the draft. A send without an answer is kept: the same recipient and
   * amount resume it with the same key instead of a second Pix (QA 5.7 m4).
   */
  start(): void {
    this.draftValue = null;
    if (!this.unanswered) this.pending = null;
    this.last = null;
  }

  choose(key: string, recipient: Recipient): void {
    this.draftValue = { key, recipient, amount: null };
  }

  setAmount(amount: Money): void {
    if (!this.draftValue) return;
    this.draftValue = { ...this.draftValue, amount };
  }

  /**
   * PIX-12 opens: the draft's send and its Idempotency-Key are made now, once, synchronously
   * (pix.md). An unanswered send of the same recipient and amount is reused; a different draft
   * parks it (`replaced`) instead of dropping it, and the first draft takes it back.
   */
  openReview(): void {
    const draft = this.draftValue;
    if (!draft?.amount) return;
    if (this.pending && this.matches(this.pending)) return;
    if (this.inflight) return;
    if (this.replaced && this.matches(this.replaced)) {
      // Back to the first Pix before the new one was sent: same key, still unanswered.
      this.pending = this.replaced;
      this.replaced = null;
      this.unanswered = true;
      return;
    }
    if (this.unanswered && this.pending) this.replaced = this.pending;
    this.pending = this.prepare(draft.key, draft.amount);
    this.unanswered = false;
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

  /**
   * PIX-12 "Enviar Pix" (and its retries): one `pix` decision. A confirm while another is in
   * flight returns that one's promise: never a second send.
   */
  confirm(): Promise<PixOutcome> {
    const draft = this.draftValue;
    if (this.inflight) {
      // The same Pix (also from a review reopened after "X", 5.7b): join it, never a second send.
      if (!draft?.amount || !this.inflightSend || this.matches(this.inflightSend)) {
        return this.inflight;
      }
      // A different Pix while the closed review's send is still running: it goes after that
      // one has an answer (or none), so the first send is resumed or parked, never lost.
      return this.inflight.then(() => this.confirm());
    }
    if (!draft?.amount) return Promise.resolve(invalid());
    this.openReview();
    const pending = this.pending!;
    const run = async (): Promise<PixOutcome> => {
      try {
        const outcome = pixOutcome(await pending.send());
        // The new Pix reached the bank: the person chose it over the parked one.
        this.replaced = null;
        this.answered(pending);
        if (outcome.kind !== 'error') this.remember(draft);
        return outcome;
      } catch (error) {
        return this.sendError(error, pending);
      } finally {
        this.inflight = null;
        this.inflightSend = null;
      }
    };
    this.inflightSend = pending;
    this.inflight = run();
    return this.inflight;
  }

  /**
   * One Pix outside the screens (the demo panel's `pix_burst`): the same send path, its own
   * key, tagged with the scenario whatever the panel shows meanwhile.
   */
  sendOnce(key: string, amount: Money, scenario?: DemoScenario): Promise<ActionResult> {
    return this.prepare(key, amount, scenario).send();
  }

  private matches(pending: PendingSend): boolean {
    const draft = this.draftValue;
    return draft !== null && pending.key === draft.key && pending.amount === draft.amount;
  }

  private answered(pending: PendingSend): void {
    if (this.pending === pending) {
      this.pending = null;
      this.unanswered = false;
    }
  }

  /**
   * The send of one Pix. Its Idempotency-Key is drawn now; the body (with the signals) is
   * built at the first send and then frozen, so every retry sends the same key and bytes.
   */
  private prepare(key: string, amount: Money, scenario?: DemoScenario): PendingSend {
    const idempotencyKey = this.deps.uuid();
    const tag = scenario ? { id: scenario } : undefined;
    const build = async (): Promise<UserAction<PixBody>> => {
      const signals = await this.deps.signals.build('pix', tag);
      const body: PixBody = {
        key,
        amount_brl: amount,
        ...(signals ? { app_signals: signals } : {}),
      };
      return createAction(body, () => idempotencyKey);
    };
    let current: Promise<UserAction<PixBody>> | null = null;
    let resent = false;
    const send = async (): Promise<ActionResult> => {
      current ??= build().catch((error: unknown) => {
        current = null;
        throw error;
      });
      const action = await current;
      try {
        return await this.deps.client.pix(action);
      } catch (error) {
        if (resent || !isApiError(error, 'INVALID_APP_SIGNALS') || !action.body.app_signals) {
          throw error;
        }
        // The bank checks the signals before anything is booked (and answers a booked key from
        // its booking): this key booked nothing, so one more send under a new key is safe.
        resent = true;
        const next = scenario
          ? // A scenario Pix keeps its tag: rebuilt (fresh, still tagged), never sent bare.
            await this.rebuild(key, amount, tag)
          : createAction<PixBody>({ key, amount_brl: amount }, this.deps.uuid);
        current = Promise.resolve(next);
        return this.deps.client.pix(next);
      }
    };
    return { key, amount, send };
  }

  private async rebuild(
    key: string,
    amount: Money,
    tag: { id: DemoScenario } | undefined,
  ): Promise<UserAction<PixBody>> {
    const signals = await this.deps.signals.build('pix', tag);
    const body: PixBody = { key, amount_brl: amount, ...(signals ? { app_signals: signals } : {}) };
    return createAction(body, this.deps.uuid);
  }

  private sendError(error: unknown, pending: PendingSend): PixOutcome {
    if (mayHaveRun(error)) {
      // It may have reached the bank: the parked send is given up for this one.
      this.replaced = null;
      // Keep the key for the retry; the draft is locked until an answer comes.
      if (this.pending === pending) this.unanswered = true;
      return { kind: 'unconfirmed' };
    }
    this.answered(pending);
    if (isApiError(error, 'PIX_LIMIT_EXCEEDED')) {
      return { kind: 'over_limit', period: periodAt(this.now()) };
    }
    if (isApiError(error, 'INSUFFICIENT_FUNDS')) return { kind: 'insufficient_funds' };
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
