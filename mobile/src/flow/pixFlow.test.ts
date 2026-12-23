import { BankClient } from '../api/client';
import { BankApiError } from '../api/errors';
import { SessionManager } from '../api/session';
import type { ActionResult, Challenge, Operation, Recipient } from '../api/types';
import type { AppSignalsV1 } from '../signals/appSignals';
import { scriptedFetch, uuidSequence } from '../test/fakes';
import { deniedVariant, finalOutcome, PixFlow, pixOutcome } from './pixFlow';

const SIGNALS: AppSignalsV1 = {
  schema_version: 'app-signals-v1',
  source: 'device',
  collected_at: '2026-12-23T12:00:00.000Z',
  typing: {
    field: 'pix_amount',
    sample_size: 4,
    interval_mean_ms: 180,
    interval_stdev_ms: 20,
    pasted: false,
  },
};

const RECIPIENT: Recipient = {
  key_type: 'phone',
  masked_key: '+5511•••••4321',
  name: 'João S.',
  masked_document: '***.123.456-**',
  bank: 'Banco Exemplo 001',
};

const OP: Operation = {
  operation_id: 'op-1',
  kind: 'pix',
  status: 'completed',
  amount_brl: '150.00',
  created_at: '2026-12-23T12:00:00Z',
  review_deadline: null,
  result: null,
  details: { recipient_name: 'João S.', recipient_key_type: 'phone' },
};

const OTP: Challenge = {
  challenge_id: 'c1',
  factor: 'otp_sms',
  status: 'pending',
  dispatched: false,
  remaining_attempts: null,
  expires_at: '2026-12-23T12:05:00Z',
  why_category: 'high_value',
};

type Reply = { status: number; body?: unknown } | Error;

function setup(
  replies: Reply[],
  signals: AppSignalsV1 | null = SIGNALS,
  now = Date.UTC(2026, 11, 23, 15),
) {
  const { impl, calls } = scriptedFetch(replies);
  const session = new SessionManager();
  session.start({
    token: 'tok',
    idle_timeout_seconds: 600,
    handle: 'marina',
    first_name: 'Marina',
    password_set: true,
  });
  const client = new BankClient({
    baseUrl: 'http://bank.test',
    session,
    fetchImpl: impl,
    maxAttempts: 1,
    sleep: async () => undefined,
  });
  const build = jest.fn(async () => signals);
  const flow = new PixFlow({ client, uuid: uuidSequence(), signals: { build }, now: () => now });
  const pixCalls = () => calls.filter((c) => c.url.endsWith('/v1/pix'));
  return { flow, calls, pixCalls, build };
}

const ok = (result: ActionResult) => ({ status: 200, body: result });
const err = (status: number, error: string) => ({ status, body: { error, message: 'm' } });

describe('pixOutcome: every ActionResult a Pix can get', () => {
  it('maps completed, challenge, in review and denied', () => {
    expect(pixOutcome({ status: 'completed', operation: OP })).toEqual({
      kind: 'sent',
      operation: OP,
      released: false,
    });
    expect(
      pixOutcome({ status: 'challenge_required', challenge: OTP, operation: OP }),
    ).toMatchObject({ kind: 'challenge', challenge: OTP });
    expect(
      pixOutcome({ status: 'in_review', why_category: 'new_account', operation: OP }),
    ).toMatchObject({ kind: 'held', why: 'new_account' });
    expect(
      pixOutcome({ status: 'denied', why_category: 'high_value', operation: OP }),
    ).toMatchObject({ kind: 'denied', variant: 'a' });
  });

  it('never shows "sent" without an operation or for an unknown status', () => {
    for (const result of [
      { status: 'completed' },
      { status: 'in_review' },
      { status: 'challenge_required' },
      { status: 'allowed' },
    ] as ActionResult[]) {
      expect(pixOutcome(result).kind).toBe('error');
    }
  });

  it.each([
    [{ ...OP, status: 'denied', result: 'insufficient_funds' }, null, undefined, 'funds'],
    [{ ...OP, status: 'denied', result: 'limit_exceeded' }, null, undefined, 'limit'],
    [{ ...OP, status: 'denied', result: 'expired' }, null, undefined, 'd'],
    [{ ...OP, status: 'denied', result: 'denied' }, null, undefined, 'c'],
    [{ ...OP, status: 'denied', result: 'not_reviewed' }, null, undefined, 'c'],
    [{ ...OP, status: 'denied' }, 'high_value', 'failed', 'c'],
    [{ ...OP, status: 'denied' }, 'high_value', 'expired', 'c'],
    [{ ...OP, status: 'denied' }, 'protection_mode', undefined, 'b'],
    [null, 'protection_mode', undefined, 'b'],
    [{ ...OP, status: 'denied' }, 'new_place', undefined, 'a'],
    [null, null, undefined, 'a'],
    // 5.7 Q9: the floor alone is its own neutral variant; a failed challenge is still C.
    [{ ...OP, status: 'denied' }, 'security_floor', undefined, 'floor'],
    [null, 'security_floor', undefined, 'floor'],
    [{ ...OP, status: 'denied' }, 'security_floor', 'failed', 'c'],
  ] as const)('denied variant %#', (op, why, challenge, variant) => {
    expect(deniedVariant(op as Operation | null, why, challenge)).toBe(variant);
  });

  it('finalOutcome: released, denied, expired; open states are not final', () => {
    expect(finalOutcome({ ...OP, result: 'released' })).toMatchObject({
      kind: 'sent',
      released: true,
    });
    expect(finalOutcome({ ...OP, status: 'denied', result: 'expired' })).toMatchObject({
      kind: 'denied',
      variant: 'd',
    });
    expect(finalOutcome({ ...OP, status: 'denied', result: 'denied' })).toMatchObject({
      variant: 'c',
    });
    expect(finalOutcome({ ...OP, status: 'in_review' })).toBeNull();
    expect(finalOutcome({ ...OP, status: 'awaiting_challenge' })).toBeNull();
  });
});

describe('PixFlow: one Idempotency-Key per confirm', () => {
  it('sends the draft once with its signals, and remembers the recipient', async () => {
    const { flow, pixCalls, build } = setup([ok({ status: 'completed', operation: OP })]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(await flow.confirm()).toMatchObject({ kind: 'sent' });
    expect(build).toHaveBeenCalledWith('pix', undefined);
    expect(JSON.parse(pixCalls()[0]!.body!)).toEqual({
      key: '+5511987654321',
      amount_brl: '150.00',
      app_signals: SIGNALS,
    });
    expect(pixCalls()[0]!.headers['Idempotency-Key']).toMatch(/^[0-9a-f-]{36}$/);
    expect(flow.recents).toEqual([{ key: '+5511987654321', recipient: RECIPIENT }]);
    expect(flow.awaitingAnswer).toBe(false);
  });

  it('a retry after no answer resends the same key and the same bytes; the next Pix is new', async () => {
    const { flow, pixCalls, build } = setup([
      new Error('offline'),
      err(409, 'IDEMPOTENCY_REQUEST_IN_PROGRESS'),
      err(502, 'BAD_GATEWAY'),
      ok({ status: 'completed', operation: OP }),
      ok({ status: 'completed', operation: OP }),
    ]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    expect(flow.awaitingAnswer).toBe(true);
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    expect(await flow.confirm()).toMatchObject({ kind: 'sent' });
    const [a, b, c, d] = pixCalls();
    expect(new Set([a, b, c, d].map((x) => x!.headers['Idempotency-Key'])).size).toBe(1);
    expect(new Set([a, b, c, d].map((x) => x!.body)).size).toBe(1);
    // Signals were built once, for the one action.
    expect(build).toHaveBeenCalledTimes(1);
    // Answered: another tap is another Pix.
    await flow.confirm();
    expect(pixCalls()[4]!.headers['Idempotency-Key']).not.toBe(a!.headers['Idempotency-Key']);
  });

  it('a changed amount or a new recipient is a new action', async () => {
    const { flow, pixCalls } = setup([new Error('x'), ok({ status: 'completed', operation: OP })]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    await flow.confirm();
    flow.setAmount('150.00'); // same amount: still the same send
    expect(flow.awaitingAnswer).toBe(true);
    flow.setAmount('151.00');
    expect(flow.awaitingAnswer).toBe(false);
    await flow.confirm();
    const [first, second] = pixCalls();
    expect(second!.headers['Idempotency-Key']).not.toBe(first!.headers['Idempotency-Key']);
    expect(JSON.parse(second!.body!).amount_brl).toBe('151.00');
    flow.choose('a@exemplo.test', RECIPIENT);
    expect(flow.draft).toEqual({ key: 'a@exemplo.test', recipient: RECIPIENT, amount: null });
    flow.start();
    expect(flow.draft).toBeNull();
  });

  it('the key is fixed when the review opens; a second confirm in flight sends nothing', async () => {
    const { flow, pixCalls } = setup([ok({ status: 'completed', operation: OP })]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    flow.openReview();
    flow.openReview(); // the same draft: the same send
    const a = flow.confirm();
    const b = flow.confirm();
    expect(b).toBe(a);
    await Promise.all([a, b]);
    expect(pixCalls()).toHaveLength(1);
    expect(pixCalls()[0]!.headers['Idempotency-Key']).toBe('00000000-0000-4000-8000-000000000001');
  });

  it('an unanswered send survives a new Pix: the same draft resumes its key (QA 5.7 m4)', async () => {
    const { flow, pixCalls } = setup([
      new Error('offline'),
      ok({ status: 'completed', operation: OP }),
      ok({ status: 'completed', operation: OP }),
    ]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    flow.start();
    expect(flow.awaitingAnswer).toBe(false); // no draft
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    flow.openReview();
    expect(flow.awaitingAnswer).toBe(true);
    expect(await flow.confirm()).toMatchObject({ kind: 'sent' });
    expect(pixCalls()[1]!.headers['Idempotency-Key']).toBe(
      pixCalls()[0]!.headers['Idempotency-Key'],
    );
    // Answered: the same draft again is a new Pix.
    flow.openReview();
    await flow.confirm();
    expect(pixCalls()[2]!.headers['Idempotency-Key']).not.toBe(
      pixCalls()[0]!.headers['Idempotency-Key'],
    );
  });

  it('a different draft over an unanswered send is flagged before it replaces it (5.7 Q11)', async () => {
    const { flow, pixCalls } = setup([
      new Error('offline'),
      ok({ status: 'completed', operation: OP }),
    ]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(flow.replacesUnanswered).toBe(false); // nothing pending yet
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    expect(flow.replacesUnanswered).toBe(false); // the same draft resumes its key
    flow.start();
    flow.choose('+5511987654321', RECIPIENT);
    expect(flow.replacesUnanswered).toBe(false); // no amount yet
    flow.setAmount('151.00');
    expect(flow.replacesUnanswered).toBe(true);
    flow.setAmount('150.00');
    expect(flow.replacesUnanswered).toBe(false);
    flow.choose('a@exemplo.test', RECIPIENT);
    flow.setAmount('150.00');
    expect(flow.replacesUnanswered).toBe(true);
    // Confirmed: the review has its own key; the first send is parked until this one is sent,
    // so the draft still counts as replacing it.
    flow.openReview();
    expect(flow.replacesUnanswered).toBe(true);
    expect(await flow.confirm()).toMatchObject({ kind: 'sent' });
    expect(pixCalls()[1]!.headers['Idempotency-Key']).not.toBe(
      pixCalls()[0]!.headers['Idempotency-Key'],
    );
    expect(flow.replacesUnanswered).toBe(false);
  });

  it("a different Pix while a closed review's send runs waits for it, then its own key (5.7b)", async () => {
    let releaseFirst: () => void = () => undefined;
    const { flow, pixCalls } = setup([
      new Error('offline'),
      ok({ status: 'completed', operation: OP }),
      ok({ status: 'completed', operation: OP }),
    ]);
    const firstDone = new Promise<void>((r) => (releaseFirst = r));
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    const first = flow.confirm().finally(releaseFirst);
    // "X", then a different Pix: the dialog would ask, the first send is still running.
    flow.start();
    flow.choose('a@exemplo.test', RECIPIENT);
    flow.setAmount('20.00');
    expect(flow.replacesUnanswered).toBe(true);
    const second = flow.confirm();
    expect(second).not.toBe(first);
    expect(await first).toEqual({ kind: 'unconfirmed' });
    await firstDone;
    expect(await second).toMatchObject({ kind: 'sent' });
    expect(pixCalls()[1]!.headers['Idempotency-Key']).not.toBe(
      pixCalls()[0]!.headers['Idempotency-Key'],
    );
    // B reached the bank: the first is given up; the same draft again is a new Pix.
    flow.start();
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(flow.replacesUnanswered).toBe(false);
    await flow.confirm();
    expect(new Set(pixCalls().map((c) => c.headers['Idempotency-Key'])).size).toBe(3);
  });

  it('QA 5.7b M1: the replaced send is parked until the new Pix may have reached the bank', async () => {
    const { flow, pixCalls } = setup([
      new Error('offline'), // A: no answer
      err(422, 'PIX_LIMIT_EXCEEDED'), // B: refused before any booking, A stays parked
      ok({ status: 'completed', operation: OP }), // A again: its own key
    ]);
    const key = (i: number) => pixCalls()[i]!.headers['Idempotency-Key'];
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    flow.start();
    flow.choose('a@exemplo.test', RECIPIENT);
    flow.setAmount('9000.00');
    flow.openReview();
    expect(flow.awaitingAnswer).toBe(false);
    expect(await flow.confirm()).toMatchObject({ kind: 'over_limit' });
    // A third draft still asks first; the first one resumes its key, unanswered.
    flow.start();
    flow.choose('b@exemplo.test', RECIPIENT);
    flow.setAmount('10.00');
    expect(flow.replacesUnanswered).toBe(true);
    flow.start();
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(flow.replacesUnanswered).toBe(false);
    flow.openReview();
    expect(flow.awaitingAnswer).toBe(true);
    expect(await flow.confirm()).toMatchObject({ kind: 'sent' });
    expect(key(2)).toBe(key(0));
    expect(key(1)).not.toBe(key(0));
  });

  it('QA 5.7b M1: once the new Pix may have reached the bank, the replaced send is given up', async () => {
    const { flow, pixCalls } = setup([
      new Error('offline'), // A: no answer
      new Error('offline'), // B: no answer either, it may have booked: A is given up
      ok({ status: 'completed', operation: OP }), // A again: a new Pix under a new key
    ]);
    const key = (i: number) => pixCalls()[i]!.headers['Idempotency-Key'];
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    await flow.confirm();
    flow.start();
    flow.choose('a@exemplo.test', RECIPIENT);
    flow.setAmount('20.00');
    flow.openReview();
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    flow.start();
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    // B is now the unanswered one: going back to A asks first.
    expect(flow.replacesUnanswered).toBe(true);
    flow.openReview();
    expect(flow.awaitingAnswer).toBe(false);
    await flow.confirm();
    expect(new Set([key(0), key(1), key(2)]).size).toBe(3);
  });

  it('a failed signals build is retried at the next confirm', async () => {
    const { flow, pixCalls, build } = setup([ok({ status: 'completed', operation: OP })]);
    build.mockRejectedValueOnce(new Error('sensor'));
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('1.00');
    expect((await flow.confirm()).kind).toBe('error');
    expect(pixCalls()).toHaveLength(0);
    expect((await flow.confirm()).kind).toBe('sent');
  });

  it('422 INVALID_APP_SIGNALS: once more without signals, under a new key; its retry keeps it', async () => {
    const { flow, pixCalls } = setup([
      err(422, 'INVALID_APP_SIGNALS'),
      new Error('offline'),
      ok({ status: 'completed', operation: OP }),
    ]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    expect(await flow.confirm()).toEqual({ kind: 'unconfirmed' });
    expect(await flow.confirm()).toMatchObject({ kind: 'sent' });
    const [first, second, third] = pixCalls();
    expect(JSON.parse(first!.body!)).toHaveProperty('app_signals');
    expect(JSON.parse(second!.body!)).not.toHaveProperty('app_signals');
    expect(second!.headers['Idempotency-Key']).not.toBe(first!.headers['Idempotency-Key']);
    expect(third!.headers['Idempotency-Key']).toBe(second!.headers['Idempotency-Key']);
    expect(third!.body).toBe(second!.body);
  });

  it('never drops stale signals on its own: a retry later still sends the same key', async () => {
    const { flow, pixCalls } = setup([new Error('x'), ok({ status: 'completed', operation: OP })]);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('150.00');
    await flow.confirm();
    // Minutes later (the signals are older than the bank's 5 minutes): same key, same body.
    await flow.confirm();
    expect(pixCalls()[1]!.body).toBe(pixCalls()[0]!.body);
  });

  it('without signals the field is omitted, and a 422 is not resent', async () => {
    const { flow, pixCalls } = setup([err(422, 'INVALID_APP_SIGNALS')], null);
    flow.choose('+5511987654321', RECIPIENT);
    flow.setAmount('1.00');
    expect(await flow.confirm()).toMatchObject({ kind: 'error' });
    expect(pixCalls()).toHaveLength(1);
    expect(JSON.parse(pixCalls()[0]!.body!)).not.toHaveProperty('app_signals');
  });

  it('limit and balance refusals come before any decision, by period', async () => {
    const night = Date.UTC(2026, 11, 24, 0, 30); // 21:30 in Brasília
    const a = setup(
      [err(422, 'PIX_LIMIT_EXCEEDED'), err(422, 'INSUFFICIENT_FUNDS')],
      SIGNALS,
      night,
    );
    a.flow.choose('+5511987654321', RECIPIENT);
    a.flow.setAmount('9000.00');
    expect(await a.flow.confirm()).toEqual({ kind: 'over_limit', period: 'night' });
    expect(a.flow.awaitingAnswer).toBe(false);
    expect(await a.flow.confirm()).toEqual({ kind: 'insufficient_funds' });
    const b = setup([err(422, 'PIX_LIMIT_EXCEEDED')]);
    b.flow.choose('+5511987654321', RECIPIENT);
    b.flow.setAmount('9000.00');
    expect(await b.flow.confirm()).toEqual({ kind: 'over_limit', period: 'day' });
  });

  it('an error that ran nothing ends the action; a draft without an amount sends nothing', async () => {
    const { flow, pixCalls } = setup([err(401, 'SESSION_EXPIRED')]);
    expect(await flow.confirm()).toMatchObject({ kind: 'error' });
    flow.choose('+5511987654321', RECIPIENT);
    expect(await flow.confirm()).toMatchObject({ kind: 'error' });
    expect(pixCalls()).toHaveLength(0);
    flow.setAmount('1.00');
    expect(await flow.confirm()).toMatchObject({ kind: 'error' });
    expect(flow.awaitingAnswer).toBe(false);
    flow.start();
    flow.setAmount('2.00'); // no draft: ignored
    expect(flow.draft).toBeNull();
  });

  it('keeps the 5 latest recipients, newest first, without repeats', async () => {
    const replies = Array.from({ length: 7 }, () => ok({ status: 'completed', operation: OP }));
    const { flow } = setup(replies);
    for (const key of ['a', 'b', 'c', 'd', 'e', 'f', 'b']) {
      flow.choose(key, { ...RECIPIENT, name: key });
      flow.setAmount('1.00');
      await flow.confirm();
    }
    expect(flow.recents.map((r) => r.key)).toEqual(['b', 'f', 'e', 'd', 'c']);
  });

  it('sendOnce: its own key, tagged with the scenario', async () => {
    const { flow, pixCalls, build } = setup([
      ok({ status: 'in_review', operation: OP }),
      ok({ status: 'in_review', operation: OP }),
    ]);
    await flow.sendOnce('k', '700.00', 'pix_burst');
    await flow.sendOnce('k', '700.00');
    expect(build).toHaveBeenNthCalledWith(1, 'pix', { id: 'pix_burst' });
    expect(build).toHaveBeenNthCalledWith(2, 'pix', undefined);
    expect(pixCalls()[0]!.headers['Idempotency-Key']).not.toBe(
      pixCalls()[1]!.headers['Idempotency-Key'],
    );
  });
});

describe('PixFlow: lookup', () => {
  it('found, invalid key, and an error', async () => {
    const { flow, calls } = setup([
      { status: 200, body: RECIPIENT },
      err(422, 'INVALID_PIX_KEY'),
      new Error('offline'),
    ]);
    expect(await flow.lookup('+5511987654321')).toEqual({
      kind: 'found',
      key: '+5511987654321',
      recipient: RECIPIENT,
    });
    // A read: no Idempotency-Key, the key in the body, never in the URL.
    expect(calls[0]!.headers['Idempotency-Key']).toBeUndefined();
    expect(calls[0]!.url).toBe('http://bank.test/v1/pix/keys/lookup');
    expect(JSON.parse(calls[0]!.body!)).toEqual({ key: '+5511987654321' });
    expect(await flow.lookup('x')).toEqual({ kind: 'not_found' });
    expect((await flow.lookup('y')).kind).toBe('error');
  });
});

describe('PixFlow: the challenge relay', () => {
  it('dispatch, a wrong answer, then a pass completes the Pix', async () => {
    const { flow, calls } = setup([
      ok({ status: 'challenge_required', challenge: { ...OTP, dispatched: true } }),
      ok({
        status: 'challenge_required',
        challenge: { ...OTP, dispatched: true, remaining_attempts: 2 },
      }),
      ok({ status: 'completed', challenge: { ...OTP, status: 'passed' }, operation: OP }),
    ]);
    expect(await flow.dispatch(OTP)).toMatchObject({ kind: 'challenge' });
    expect(await flow.attempt(OTP, '000000')).toMatchObject({
      kind: 'challenge',
      challenge: { remaining_attempts: 2 },
    });
    expect(await flow.attempt(OTP, '123456')).toMatchObject({ kind: 'sent' });
    expect(calls[0]!.url).toBe('http://bank.test/v1/challenges/c1/dispatch');
    expect(calls[0]!.headers.Authorization).toBe('Bearer tok');
    expect(JSON.parse(calls[2]!.body!)).toEqual({ factor: 'otp_sms', answer: '123456' });
    expect(new Set(calls.map((c) => c.headers['Idempotency-Key'])).size).toBe(3);
    // Final: nothing left to retry (the code is forgotten).
    expect(await flow.retryLast()).toMatchObject({ kind: 'error' });
  });

  it('a failed challenge is PIX-24 C; expiry and exhausted attempts too', async () => {
    const { flow } = setup([
      ok({ status: 'denied', why_category: 'high_value', challenge: { ...OTP, status: 'failed' } }),
      err(409, 'CHALLENGE_EXPIRED'),
      err(409, 'CHALLENGE_MAX_ATTEMPTS'),
      err(404, 'CHALLENGE_NOT_FOUND'),
    ]);
    for (let i = 0; i < 4; i++) {
      expect(await flow.attempt(OTP, '1')).toMatchObject({ kind: 'denied', variant: 'c' });
    }
  });

  it('503 at the relay: "Tentar de novo" resends the same key and answer', async () => {
    const { flow, calls } = setup([
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      new Error('offline'),
      ok({ status: 'completed', operation: OP }),
    ]);
    expect(await flow.attempt(OTP, '123456')).toEqual({ kind: 'unavailable' });
    expect(await flow.retryLast()).toEqual({ kind: 'unconfirmed' });
    expect(await flow.retryLast()).toMatchObject({ kind: 'sent' });
    expect(new Set(calls.map((c) => c.headers['Idempotency-Key'])).size).toBe(1);
    expect(new Set(calls.map((c) => c.body)).size).toBe(1);
  });

  it('other relay errors are shown as errors; refresh reads the operation', async () => {
    const { flow, calls } = setup([
      err(422, 'CHALLENGE_WRONG_FACTOR'),
      { status: 200, body: { ...OP, status: 'in_review' } },
    ]);
    const out = await flow.attempt(OTP, '1');
    expect(out.kind).toBe('error');
    expect(((out as { error: unknown }).error as BankApiError).code).toBe('CHALLENGE_WRONG_FACTOR');
    expect((await flow.refresh('op 1')).status).toBe('in_review');
    expect(calls[1]!.url).toBe('http://bank.test/v1/pix/op%201');
  });
});
