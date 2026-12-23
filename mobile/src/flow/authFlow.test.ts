import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import type { ActionResult, Challenge } from '../api/types';
import type { DeviceCredential } from '../device/credential';
import type { AppSignalsBuilder } from '../signals/appSignals';
import { MemoryStore, nodeCrypto, scriptedFetch, uuidSequence } from '../test/fakes';
import { AuthFlow } from './authFlow';
import { bootstrap } from './bootstrap';

const CREDENTIAL: DeviceCredential = {
  installId: '7d3f6c1a-2b4e-4f60-9a8b-0c1d2e3f4a5b',
  deviceSecret: 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8', // gitleaks:allow (public SHA-256 test vector of bytes 0..31)
  deviceSecretSha256: '630dcd2966c4336691125448bbb25b4ff412a49c732db2c8abc1b8581bd710dd', // gitleaks:allow (public SHA-256 test vector of bytes 0..31)
};
const SESSION = {
  token: 'tok',
  idle_timeout_seconds: 600,
  handle: 'marina',
  first_name: 'Marina',
  password_set: true,
};
const CHALLENGE: Challenge = {
  challenge_id: 'c1',
  factor: 'otp_sms',
  status: 'pending',
  dispatched: false,
  remaining_attempts: null,
  expires_at: '2026-12-23T12:05:00Z',
  why_category: 'new_place',
  demo_otp_code: '123456',
};
const err = (status: number, error: string, extra: object = {}) => ({
  status,
  body: { error, message: 'm', ...extra },
});

function setup(replies: Parameters<typeof scriptedFetch>[0], signals?: AppSignalsBuilder) {
  const { impl, calls } = scriptedFetch(replies);
  const client = new BankClient({
    baseUrl: 'http://bank',
    session: new SessionManager(() => 0),
    fetchImpl: impl,
    sleep: async () => {},
  });
  const remembered: string[] = [];
  const flow = new AuthFlow({
    client,
    credential: CREDENTIAL,
    uuid: uuidSequence(),
    signals: signals ?? { build: async () => null },
    // The fixtures' signals are collected at 12:00:00Z: the bank's clock is just after.
    now: () => Date.parse('2026-12-23T12:00:30Z'),
    onSession: (s) => {
      remembered.push(s.handle);
    },
  });
  const body = (i: number) => JSON.parse(calls[i]!.body!);
  const key = (i: number) => calls[i]!.headers['Idempotency-Key'];
  return { flow, calls, client, remembered, body, key };
}

describe('login', () => {
  it('sends the digest, never the secret, and lands home on allow', async () => {
    const { flow, calls, remembered, body, client } = setup([
      { status: 200, body: { status: 'completed', session: SESSION } },
    ]);
    const outcome = await flow.login('marina', '2468');
    expect(outcome).toMatchObject({ kind: 'home', origin: 'login' });
    expect(calls[0]!.url).toBe('http://bank/v1/sessions');
    expect(body(0)).toEqual({
      handle: 'marina',
      password: '2468',
      install_id: CREDENTIAL.installId,
      device_secret_sha256: CREDENTIAL.deviceSecretSha256,
    });
    expect(calls[0]!.body).not.toContain(CREDENTIAL.deviceSecret);
    expect(body(0)).not.toHaveProperty('app_signals');
    expect(remembered).toEqual(['marina']);
    expect(client.session.current?.token).toBe('tok');
  });

  it('a step-up goes to the challenge with its flow token', async () => {
    const result: ActionResult = {
      status: 'challenge_required',
      why_category: 'new_place',
      challenge: CHALLENGE,
      flow_token: 'flow-1',
    };
    const { flow } = setup([{ status: 200, body: result }]);
    await expect(flow.login('marina', '2468')).resolves.toEqual({
      kind: 'challenge',
      challenge: CHALLENGE,
      flowToken: 'flow-1',
      origin: 'login',
    });
  });

  it.each([
    [
      { status: 200, body: { status: 'denied', why_category: 'protection_mode' } },
      { kind: 'denied', variant: 'login', why: 'protection_mode' },
    ],
    [{ status: 200, body: { status: 'in_review' } }, { kind: 'review' }],
    [err(409, 'INSTALL_NOT_BOUND'), { kind: 'needs_binding' }],
    [err(503, 'ORCHESTRATOR_UNAVAILABLE'), { kind: 'unavailable' }],
  ])('%j → %j', async (reply, expected) => {
    const { flow } = setup([reply]);
    await expect(flow.login('marina', '2468')).resolves.toEqual(expected);
  });

  it('a malformed answer is never treated as allowed', async () => {
    const { flow, client } = setup([
      { status: 200, body: { status: 'completed' } },
      { status: 200, body: { status: 'challenge_required' } },
      { status: 200, body: { status: 'allowed_maybe' } },
    ]);
    for (let i = 0; i < 3; i++) {
      expect((await flow.login('marina', '2468')).kind).toBe('error');
    }
    expect(client.session.current).toBeNull();
  });

  it('wrong password is an inline error', async () => {
    const { flow } = setup([err(401, 'INVALID_CREDENTIALS', { remaining_attempts: 2 })]);
    const outcome = await flow.login('marina', '1111');
    expect(outcome.kind).toBe('error');
  });

  it('each tap is a new key; retryLast reuses the last key and body after a 503', async () => {
    const { flow, key, calls } = setup([
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      { status: 200, body: { status: 'completed', session: SESSION } },
      err(401, 'INVALID_CREDENTIALS', { remaining_attempts: 2 }),
    ]);
    expect(flow.canRetry).toBe(false);
    await flow.login('marina', '2468');
    expect(flow.canRetry).toBe(true);
    await flow.retryLast();
    expect(await flow.retryLast()).toMatchObject({ kind: 'home' });
    expect(key(1)).toBe(key(0));
    expect(key(2)).toBe(key(0));
    expect(calls[1]!.body).toBe(calls[0]!.body);
    await flow.login('marina', '2468');
    expect(key(3)).not.toBe(key(0));
  });

  it('a replayed login whose session ended logs in again with a new key', async () => {
    const { flow, key } = setup([
      err(401, 'SESSION_EXPIRED'),
      { status: 200, body: { status: 'completed', session: SESSION } },
    ]);
    expect(await flow.login('marina', '2468')).toMatchObject({ kind: 'home' });
    expect(key(1)).not.toBe(key(0));
  });

  it('retryLast without an action is an error', async () => {
    const { flow } = setup([]);
    expect((await flow.retryLast()).kind).toBe('error');
  });

  it('attaches app_signals when the builder gives them', async () => {
    const signals = {
      schema_version: 'app-signals-v1' as const,
      source: 'device' as const,
      collected_at: '2026-12-23T12:00:00Z',
    };
    const { flow, body } = setup(
      [{ status: 200, body: { status: 'completed', session: SESSION } }],
      {
        build: async () => signals,
      },
    );
    await flow.login('marina', '2468');
    expect(body(0).app_signals).toEqual(signals);
  });
});

describe('the last action', () => {
  it.each([
    [{ status: 200, body: { status: 'denied' } }],
    [{ status: 200, body: { status: 'in_review' } }],
    [{ status: 200, body: { status: 'completed', session: SESSION } }],
  ])('is forgotten when the flow ends (%j)', async (reply) => {
    const { flow } = setup([reply]);
    await flow.login('marina', '2468');
    expect(flow.canRetry).toBe(false);
    expect(flow.lastKind).toBeNull();
  });

  it('is kept, with its kind, while the flow goes on', async () => {
    const { flow } = setup([
      err(409, 'INSTALL_NOT_BOUND'),
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
    ]);
    await flow.login('marina', '2468');
    expect(flow.lastKind).toBe('login');
    await flow.bind('marina', '2468');
    expect(flow.lastKind).toBe('bind');
    await flow.attempt(CHALLENGE, 'f', 'login', '1');
    expect(flow.lastKind).toBe('attempt');
  });
});

describe('binding', () => {
  it('sends the secret once, to /bindings, and ends on the bound screen', async () => {
    const { flow, calls, body } = setup([
      { status: 200, body: { status: 'completed', session: SESSION } },
    ]);
    expect(await flow.bind('marina', '2468')).toMatchObject({ kind: 'home', origin: 'binding' });
    expect(calls[0]!.url).toBe('http://bank/v1/bindings');
    expect(body(0)).toEqual({
      handle: 'marina',
      password: '2468',
      install_id: CREDENTIAL.installId,
      device_secret: CREDENTIAL.deviceSecret,
    });
  });

  it('the limit answers the bound phones; the replacement goes in the body', async () => {
    const devices = [
      { binding_id: 'b1', bound_at: '2026-12-01T00:00:00Z', last_seen_at: '2026-12-20T00:00:00Z' },
    ];
    const { flow, body } = setup([
      err(409, 'BINDING_LIMIT_REACHED', { bound_devices: devices }),
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
    ]);
    expect(await flow.bind('marina', '2468')).toEqual({ kind: 'replace_device', devices });
    expect(await flow.bind('marina', '2468', 'b1')).toEqual({ kind: 'unavailable' });
    expect(body(1).replace_binding_id).toBe('b1');
  });
});

describe('bad or stale signals never fail the request (ADR-0052 §5)', () => {
  const SIGNALS = {
    schema_version: 'app-signals-v1' as const,
    source: 'device' as const,
    collected_at: '2026-12-23T12:00:00.000Z',
  };
  const signals = { build: async () => SIGNALS };
  const OK = { status: 200, body: { status: 'completed', session: SESSION } };

  it('a 422 INVALID_APP_SIGNALS is sent once more without them, under a new key', async () => {
    const { flow, body, key, calls } = setup([err(422, 'INVALID_APP_SIGNALS'), OK], signals);
    expect((await flow.login('marina', '2468')).kind).toBe('home');
    expect(calls).toHaveLength(2);
    expect(body(0).app_signals).toEqual(SIGNALS);
    expect(body(1)).not.toHaveProperty('app_signals');
    expect(body(1).password).toBe('2468');
    expect(key(1)).not.toBe(key(0));
  });

  it('only once: a second 422 is an error, and a 422 without signals is not retried', async () => {
    const twice = setup(
      [err(422, 'INVALID_APP_SIGNALS'), err(422, 'INVALID_APP_SIGNALS')],
      signals,
    );
    expect((await twice.flow.bind('marina', '2468')).kind).toBe('error');
    expect(twice.calls).toHaveLength(2);
    const bare = setup([err(422, 'INVALID_APP_SIGNALS')]);
    expect((await bare.flow.login('marina', '2468')).kind).toBe('error');
    expect(bare.calls).toHaveLength(1);
  });

  it('a 503 retried after the signals went stale drops them, under a new key', async () => {
    let now = Date.parse('2026-12-23T12:00:30Z');
    const { impl, calls } = scriptedFetch([
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      OK,
    ]);
    const client = new BankClient({
      baseUrl: 'http://bank',
      session: new SessionManager(() => 0),
      fetchImpl: impl,
      maxAttempts: 1,
      sleep: async () => {},
    });
    const flow = new AuthFlow({
      client,
      credential: CREDENTIAL,
      uuid: uuidSequence(),
      signals,
      now: () => now,
    });
    expect((await flow.login('marina', '2468')).kind).toBe('unavailable');
    // A quick retry: same key, same body.
    expect((await flow.retryLast()).kind).toBe('unavailable');
    expect(calls[1]!.headers['Idempotency-Key']).toBe(calls[0]!.headers['Idempotency-Key']);
    expect(calls[1]!.body).toBe(calls[0]!.body);
    // Five minutes later the signals would be refused: they are dropped, with a new key.
    now += 5 * 60 * 1000;
    expect((await flow.retryLast()).kind).toBe('home');
    expect(JSON.parse(calls[2]!.body!)).not.toHaveProperty('app_signals');
    expect(calls[2]!.headers['Idempotency-Key']).not.toBe(calls[0]!.headers['Idempotency-Key']);
  });
});

describe('account opening (onboarding)', () => {
  it('one profile_change with the onboarding signals, the secret once, and a key', async () => {
    const build = jest.fn(async () => ({
      schema_version: 'app-signals-v1' as const,
      source: 'device' as const,
      collected_at: '2026-12-23T12:00:00.000Z',
      typing: null,
    }));
    const { flow, calls, body, key } = setup(
      [{ status: 200, body: { status: 'completed', session: SESSION } }],
      { build },
    );
    const outcome = await flow.openAccount('synth-01');
    expect(build).toHaveBeenCalledWith('onboarding');
    expect(calls[0]!.url).toBe('http://bank/v1/onboarding/accounts');
    expect(body(0)).toEqual({
      identity_id: 'synth-01',
      install_id: CREDENTIAL.installId,
      device_secret: CREDENTIAL.deviceSecret,
      app_signals: await build.mock.results[0]!.value,
    });
    expect(key(0)).toBeTruthy();
    expect(outcome).toMatchObject({ kind: 'home', origin: 'binding' });
  });

  it('an outage is an outcome', async () => {
    const { flow } = setup([
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
    ]);
    expect((await flow.openAccount('synth-02')).kind).toBe('unavailable');
    expect(flow.lastKind).toBe('open_account');
  });
});

describe('challenge', () => {
  it('dispatch and attempt carry the flow token and their own keys', async () => {
    const { flow, calls, key } = setup([
      {
        status: 200,
        body: { status: 'challenge_required', challenge: { ...CHALLENGE, dispatched: true } },
      },
      {
        status: 200,
        body: {
          status: 'challenge_required',
          challenge: { ...CHALLENGE, dispatched: true, remaining_attempts: 2 },
        },
      },
      { status: 200, body: { status: 'completed', session: SESSION } },
    ]);
    const sent = await flow.dispatch(CHALLENGE, 'flow-1', 'login');
    expect(sent).toMatchObject({ kind: 'challenge', flowToken: 'flow-1' });
    expect(await flow.attempt(CHALLENGE, 'flow-1', 'login', '000000')).toMatchObject({
      kind: 'challenge',
      challenge: { remaining_attempts: 2 },
    });
    expect(await flow.attempt(CHALLENGE, 'flow-1', 'binding', '123456')).toMatchObject({
      kind: 'home',
      origin: 'binding',
    });
    expect(calls.map((c) => c.headers.Authorization)).toEqual([
      'Bearer flow-1',
      'Bearer flow-1',
      'Bearer flow-1',
    ]);
    expect(new Set([key(0), key(1), key(2)]).size).toBe(3);
    expect(JSON.parse(calls[1]!.body!)).toEqual({ factor: 'otp_sms', answer: '000000' });
  });

  it.each([
    [
      { status: 200, body: { status: 'denied', challenge: { ...CHALLENGE, status: 'failed' } } },
      'challenge_failed',
    ],
    [
      { status: 200, body: { status: 'denied', challenge: { ...CHALLENGE, status: 'expired' } } },
      'challenge_expired',
    ],
    [err(409, 'CHALLENGE_EXPIRED'), 'challenge_expired'],
    [err(409, 'CHALLENGE_MAX_ATTEMPTS'), 'challenge_failed'],
  ])('%j ends as %s', async (reply, variant) => {
    const { flow } = setup([reply]);
    expect(await flow.attempt(CHALLENGE, 'flow-1', 'login', '1')).toMatchObject({
      kind: 'denied',
      variant,
    });
  });

  it('errors of dispatch are outcomes too', async () => {
    const { flow } = setup([
      err(503, 'ORCHESTRATOR_UNAVAILABLE'),
      err(409, 'CHALLENGE_DISPATCH_LIMIT'),
    ]);
    expect(await flow.dispatch(CHALLENGE, 'flow-1', 'login')).toEqual({ kind: 'unavailable' });
    expect((await flow.dispatch(CHALLENGE, 'flow-1', 'login')).kind).toBe('error');
    // Without a flow token the challenge needs a session; none exists, so nothing is sent.
    expect((await flow.dispatch(CHALLENGE, null, 'login')).kind).toBe('error');
  });
});

describe('sign out', () => {
  it('logs out at the bank and ends the session even if the bank fails', async () => {
    const { flow, client, calls } = setup([{ status: 204 }, err(503, 'X')]);
    client.session.start(SESSION);
    await flow.signOut();
    expect(calls[0]!.url).toBe('http://bank/v1/sessions/logout');
    expect(client.session.current).toBeNull();
    client.session.start(SESSION);
    await flow.signOut();
    expect(client.session.current).toBeNull();
    await flow.signOut(); // no session: no call
    expect(calls).toHaveLength(2);
  });
});

describe('bootstrap', () => {
  it('creates the credential, loads demo status, and remembers the account on a session', async () => {
    const store = new MemoryStore();
    const demo = {
      demo: true,
      scenarios: [],
      directives_note: '',
      otp_code: '123456',
      customers: [],
      face_captures: { 'capture-demo-ok': 'passes' },
    };
    const { impl } = scriptedFetch([
      { status: 200, body: demo },
      { status: 200, body: { status: 'completed', session: SESSION } },
    ]);
    const services = await bootstrap({
      baseUrl: 'http://bank',
      store,
      crypto: nodeCrypto,
      fetchImpl: impl,
    });
    expect(services.demo).toEqual(demo);
    expect(services.account).toBeNull();
    expect(services.credential.deviceSecret).toMatch(/^[A-Za-z0-9_-]{43}$/);
    await services.flow.login('marina', '2468');
    const again = await bootstrap({
      baseUrl: 'http://bank',
      store,
      crypto: nodeCrypto,
      fetchImpl: scriptedFetch([new TypeError('offline')]).impl,
    });
    expect(again.account).toEqual({ handle: 'marina', firstName: 'Marina' });
    expect(again.demo).toBeNull();
    expect(again.credential).toEqual(services.credential);
  });
});
