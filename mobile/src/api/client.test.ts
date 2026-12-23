import { scriptedFetch, uuidSequence } from '../test/fakes';
import { BankClient } from './client';
import { BankApiError } from './errors';
import { createAction } from './idempotency';
import { SessionManager } from './session';
import type { ActionResult, LoginBody } from './types';

const LOGIN: LoginBody = {
  handle: 'marina',
  password: '2468',
  install_id: '7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b',
  device_secret_sha256: '630dcd2966c4336691125448bbb25b4ff412a49c732db2c8abc1b8581bd710dd', // gitleaks:allow (public SHA-256 test vector of bytes 0..31)
};
const SESSION = {
  token: 'tok',
  idle_timeout_seconds: 600,
  handle: 'marina',
  first_name: 'Marina',
  password_set: true,
};
const COMPLETED: ActionResult = { status: 'completed', session: SESSION };

function setup(replies: Parameters<typeof scriptedFetch>[0], now = { t: 0 }) {
  const { impl, calls } = scriptedFetch(replies);
  const session = new SessionManager(() => now.t);
  const sleeps: number[] = [];
  const client = new BankClient({
    baseUrl: 'http://bank.test:8100/',
    session,
    fetchImpl: impl,
    sleep: async (ms) => {
      sleeps.push(ms);
    },
  });
  return { client, calls, session, sleeps, now };
}

describe('idempotency', () => {
  it('a user action has one UUIDv4 key and a frozen body', () => {
    const uuid = uuidSequence();
    const a = createAction(LOGIN, uuid);
    const b = createAction(LOGIN, uuid);
    expect(a.key).not.toBe(b.key);
    expect(a.json).toBe(JSON.stringify(LOGIN));
    expect(Object.isFrozen(a)).toBe(true);
  });

  it('sends Idempotency-Key on a state-changing call, and the body as JSON', async () => {
    const { client, calls } = setup([{ status: 200, body: COMPLETED }]);
    const action = createAction(LOGIN, uuidSequence());
    await expect(client.login(action)).resolves.toEqual(COMPLETED);
    expect(calls[0]).toMatchObject({
      url: 'http://bank.test:8100/v1/sessions',
      method: 'POST',
      body: action.json,
    });
    expect(calls[0]!.headers['Idempotency-Key']).toBe(action.key);
    expect(calls[0]!.headers['Content-Type']).toBe('application/json');
    expect(calls[0]!.headers.Authorization).toBeUndefined();
  });

  it('retries a network error with the same key and the same bytes', async () => {
    const { client, calls, sleeps } = setup([
      new TypeError('Network request failed'),
      { status: 200, body: COMPLETED },
    ]);
    const action = createAction(LOGIN, uuidSequence());
    await client.login(action);
    expect(calls).toHaveLength(2);
    expect(calls[1]!.headers['Idempotency-Key']).toBe(calls[0]!.headers['Idempotency-Key']);
    expect(calls[1]!.body).toBe(calls[0]!.body);
    expect(sleeps).toEqual([400]);
  });

  it('retries "still running" (409 IDEMPOTENCY_REQUEST_IN_PROGRESS) with the same key', async () => {
    const { client, calls } = setup([
      { status: 409, body: { error: 'IDEMPOTENCY_REQUEST_IN_PROGRESS', message: 'running' } },
      { status: 200, body: COMPLETED },
    ]);
    await client.login(createAction(LOGIN, uuidSequence()));
    expect(new Set(calls.map((c) => c.headers['Idempotency-Key'])).size).toBe(1);
  });

  it('gives up after the attempts, keeping the key for a manual retry', async () => {
    const { client, calls } = setup([
      new TypeError('x'),
      new TypeError('x'),
      new TypeError('x'),
      { status: 200, body: COMPLETED },
    ]);
    const action = createAction(LOGIN, uuidSequence());
    await expect(client.login(action)).rejects.toMatchObject({ kind: 'network', retryable: true });
    expect(calls).toHaveLength(3);
    await client.login(action);
    expect(calls[3]!.headers['Idempotency-Key']).toBe(action.key);
  });

  it('does not auto-retry a 503: the calm screen offers the retry', async () => {
    const { client, calls } = setup([
      { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } },
    ]);
    await expect(client.login(createAction(LOGIN, uuidSequence()))).rejects.toMatchObject({
      status: 503,
      code: 'ORCHESTRATOR_UNAVAILABLE',
    });
    expect(calls).toHaveLength(1);
  });

  it('times out with a retryable error', async () => {
    jest.useFakeTimers();
    try {
      const session = new SessionManager();
      const hanging = ((_: unknown, init?: RequestInit) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(new Error('aborted')));
        })) as typeof fetch;
      const client = new BankClient({
        baseUrl: 'http://b',
        session,
        fetchImpl: hanging,
        timeoutMs: 1000,
        maxAttempts: 1,
      });
      const pending = client.customers();
      jest.advanceTimersByTime(1000);
      await expect(pending).rejects.toMatchObject({ kind: 'timeout' });
    } finally {
      jest.useRealTimers();
    }
  });
});

describe('errors from the bank', () => {
  it('keeps the code and the extras, never a message for the screen', async () => {
    const { client } = setup([
      {
        status: 409,
        body: {
          error: 'BINDING_LIMIT_REACHED',
          message: 'm',
          bound_devices: [
            {
              binding_id: 'b1',
              bound_at: '2026-12-01T00:00:00Z',
              last_seen_at: '2026-12-20T00:00:00Z',
            },
          ],
        },
      },
    ]);
    const error = await client
      .bind(createAction({ ...LOGIN, device_secret: 'x' } as never, uuidSequence()))
      .catch((e) => e);
    expect(error).toBeInstanceOf(BankApiError);
    expect(error.code).toBe('BINDING_LIMIT_REACHED');
    expect(error.boundDevices).toHaveLength(1);
  });

  it('reads remaining attempts', async () => {
    const { client } = setup([
      { status: 401, body: { error: 'INVALID_CREDENTIALS', message: 'm', remaining_attempts: 2 } },
    ]);
    const error = await client.login(createAction(LOGIN, uuidSequence())).catch((e) => e);
    expect(error.remainingAttempts).toBe(2);
  });

  it('a non-JSON error has no code', async () => {
    const { impl } = scriptedFetch([]);
    void impl;
    const session = new SessionManager();
    const client = new BankClient({
      baseUrl: 'http://b',
      session,
      fetchImpl: (async () =>
        new Response('<html>bad gateway</html>', { status: 502 })) as typeof fetch,
    });
    await expect(client.customers()).rejects.toMatchObject({
      kind: 'http',
      status: 502,
      code: null,
    });
  });

  it('an unreadable success is an invalid response', async () => {
    const session = new SessionManager();
    const client = new BankClient({
      baseUrl: 'http://b',
      session,
      fetchImpl: (async () => new Response('not json', { status: 200 })) as typeof fetch,
    });
    await expect(client.customers()).rejects.toMatchObject({ kind: 'invalid_response' });
  });
});

describe('demo-only reads', () => {
  it('a 404 outside demo mode is null', async () => {
    const { client } = setup([
      { status: 404, body: { error: 'NOT_FOUND', message: 'not found' } },
      { status: 404, body: { error: 'NOT_FOUND', message: 'not found' } },
    ]);
    await expect(client.customers()).resolves.toBeNull();
    await expect(client.demo()).resolves.toBeNull();
  });
});

describe('session', () => {
  it('sends the bearer, and touches the session on success', async () => {
    const { client, calls, session, now } = setup([
      { status: 200, body: { balance_brl: '10.00' } },
    ]);
    session.start(SESSION);
    now.t = 60_000;
    await client.me();
    expect(calls[0]!.headers.Authorization).toBe('Bearer tok');
    expect(session.current?.lastActivityAt).toBe(60_000);
  });

  it('does not call the bank with an idle session; it ends it', async () => {
    const { client, calls, session, now } = setup([]);
    const ended: string[] = [];
    session.subscribe((r) => ended.push(r));
    session.start(SESSION);
    now.t = 600_000;
    await expect(client.me()).rejects.toMatchObject({ status: 401, code: 'SESSION_EXPIRED' });
    expect(calls).toHaveLength(0);
    expect(ended).toEqual(['idle']);
  });

  it('a 401 SESSION_EXPIRED from the bank ends the session (back to login)', async () => {
    const { client, session } = setup([
      { status: 401, body: { error: 'SESSION_EXPIRED', message: 'm' } },
    ]);
    const ended: string[] = [];
    session.subscribe((r) => ended.push(r));
    session.start(SESSION);
    await expect(client.me()).rejects.toMatchObject({ code: 'SESSION_EXPIRED' });
    expect(session.current).toBeNull();
    expect(ended).toEqual(['expired']);
  });

  it('another 401 ends it as unauthenticated', async () => {
    const { client, session } = setup([
      { status: 401, body: { error: 'UNAUTHENTICATED', message: 'm' } },
    ]);
    const ended: string[] = [];
    session.subscribe((r) => ended.push(r));
    session.start(SESSION);
    await expect(client.me()).rejects.toBeInstanceOf(BankApiError);
    expect(ended).toEqual(['unauthenticated']);
  });

  it('a 401 on a call without a session (login) leaves no session to end', async () => {
    const { client, session } = setup([
      { status: 401, body: { error: 'INVALID_CREDENTIALS', message: 'm' } },
    ]);
    const ended: string[] = [];
    session.subscribe((r) => ended.push(r));
    await expect(client.login(createAction(LOGIN, uuidSequence()))).rejects.toBeInstanceOf(
      BankApiError,
    );
    expect(ended).toEqual([]);
  });

  it('logout carries the key and the bearer and accepts a 204', async () => {
    const { client, calls, session } = setup([{ status: 204 }]);
    session.start(SESSION);
    const action = createAction({} as Record<string, never>, uuidSequence());
    await expect(client.logout(action)).resolves.toBeUndefined();
    expect(calls[0]).toMatchObject({
      url: 'http://bank.test:8100/v1/sessions/logout',
      method: 'POST',
    });
    expect(calls[0]!.headers['Idempotency-Key']).toBe(action.key);
    expect(calls[0]!.headers.Authorization).toBe('Bearer tok');
  });
});

describe('challenges', () => {
  it('use the flow token before a session exists', async () => {
    const { client, calls } = setup([
      { status: 200, body: { challenge_id: 'c1' } },
      { status: 200, body: { status: 'challenge_required' } },
      { status: 200, body: COMPLETED },
    ]);
    await client.challenge('c1', 'flow-1');
    const dispatch = createAction({} as Record<string, never>, uuidSequence());
    await client.dispatch('c1', dispatch, 'flow-1');
    const attempt = createAction(
      { factor: 'otp_sms', answer: '123456' },
      uuidSequence('11111111-0000-4000-8000-'),
    );
    await client.attempt('c1', attempt, 'flow-1');
    expect(calls.map((c) => [c.method, c.url, c.headers.Authorization])).toEqual([
      ['GET', 'http://bank.test:8100/v1/challenges/c1', 'Bearer flow-1'],
      ['POST', 'http://bank.test:8100/v1/challenges/c1/dispatch', 'Bearer flow-1'],
      ['POST', 'http://bank.test:8100/v1/challenges/c1/attempts', 'Bearer flow-1'],
    ]);
    expect(calls[1]!.headers['Idempotency-Key']).toBe(dispatch.key);
    expect(calls[2]!.headers['Idempotency-Key']).toBe(attempt.key);
    expect(JSON.parse(calls[2]!.body!)).toEqual({ factor: 'otp_sms', answer: '123456' });
  });

  it('use the session without a flow token', async () => {
    const { client, calls, session } = setup([{ status: 200, body: { challenge_id: 'c1' } }]);
    session.start(SESSION);
    await client.challenge('c1', null);
    expect(calls[0]!.headers.Authorization).toBe('Bearer tok');
  });
});

describe('bank clock offset (Date header)', () => {
  function withDate(date: string | null) {
    const impl = (async () =>
      new Response(JSON.stringify(null), {
        status: 404,
        headers: date ? { Date: date } : {},
      })) as typeof fetch;
    return new BankClient({
      baseUrl: 'http://bank',
      session: new SessionManager(),
      fetchImpl: impl,
      clock: () => Date.parse('2026-12-23T12:00:00.000Z'),
    });
  }

  it('learns how far the bank is ahead, beyond the tolerance', async () => {
    const client = withDate('Wed, 23 Dec 2026 11:58:00 GMT');
    expect(client.serverOffsetMs).toBe(0);
    await client.demo();
    expect(client.serverOffsetMs).toBe(-119_500);
  });

  it('a small difference or no header is no correction', async () => {
    const near = withDate('Wed, 23 Dec 2026 12:00:01 GMT');
    await near.demo();
    expect(near.serverOffsetMs).toBe(0);
    const none = withDate(null);
    await none.demo();
    expect(none.serverOffsetMs).toBe(0);
    const bad = withDate('yesterday');
    await bad.demo();
    expect(bad.serverOffsetMs).toBe(0);
  });
});
