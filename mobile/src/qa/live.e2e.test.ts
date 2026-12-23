/**
 * @jest-environment node
 *
 * QA 5.5: the app's real bank client and auth flow against a running bank (BANK_DEMO=true)
 * and orchestrator (memory mode, AAO_DEMO_SCENARIOS=true). Opt-in: skipped unless
 * ORLA_E2E_BANK_URL is set (and ORLA_E2E_BANK_DOWN_URL for the 503 case: a bank whose
 * orchestrator is unreachable). No device, everything synthetic.
 */
import { createHash } from 'node:crypto';
import { request as httpRequest } from 'node:http';

import { describeError } from '../api/errors';
import { base64UrlDecode } from '../device/encoding';
import { bootstrap } from '../flow/bootstrap';
import type { FlowOutcome } from '../flow/authFlow';
import { MemoryStore, nodeCrypto, type Recorded } from '../test/fakes';

const BANK = process.env.ORLA_E2E_BANK_URL;
const BANK_DOWN = process.env.ORLA_E2E_BANK_DOWN_URL;
const live = BANK ? describe : describe.skip;
const liveDown = BANK_DOWN ? describe : describe.skip;

/** jest-expo replaces the global fetch with a mock, so the real one is node:http. */
function nodeFetch(url: string, init: RequestInit = {}): Promise<Response> {
  return new Promise((resolve, reject) => {
    const req = httpRequest(
      url,
      { method: init.method ?? 'GET', headers: init.headers as Record<string, string> },
      (res) => {
        const chunks: Buffer[] = [];
        res.on('data', (c: Buffer) => chunks.push(c));
        res.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8');
          const status = res.statusCode ?? 0;
          resolve({
            ok: status >= 200 && status < 300,
            status,
            headers: { get: (h: string) => (res.headers[h.toLowerCase()] as string) ?? null },
            json: async () => JSON.parse(text) as unknown,
            text: async () => text,
          } as unknown as Response);
        });
      },
    );
    req.on('error', reject);
    if (init.body) req.write(init.body as string);
    req.end();
  });
}

function recordingFetch() {
  const calls: (Recorded & { status: number; replayed: string | null })[] = [];
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = await nodeFetch(String(input), init);
    calls.push({
      url: String(input),
      method: init?.method ?? 'GET',
      headers: { ...(init?.headers as Record<string, string>) },
      body: init?.body as string | undefined,
      status: res.status,
      replayed: res.headers.get('Idempotent-Replayed'),
    });
    return res;
  }) as typeof fetch;
  return { impl, calls };
}

async function passChallenge(
  services: Awaited<ReturnType<typeof bootstrap>>,
  outcome: FlowOutcome,
): Promise<FlowOutcome> {
  let current = outcome;
  for (let i = 0; i < 4 && current.kind === 'challenge'; i += 1) {
    const { challenge, flowToken, origin } = current;
    if (challenge.factor.startsWith('otp')) {
      let c = challenge;
      if (!c.dispatched) {
        const sent = await services.flow.dispatch(c, flowToken, origin);
        if (sent.kind !== 'challenge') return sent;
        c = sent.challenge;
      }
      expect(c.demo_otp_code).toBe('123456');
      current = await services.flow.attempt(c, flowToken, origin, c.demo_otp_code ?? '');
    } else if (challenge.factor === 'transactional_password') {
      current = await services.flow.attempt(challenge, flowToken, origin, '2468');
    } else {
      current = await services.flow.attempt(challenge, flowToken, origin, 'capture-demo-ok');
    }
  }
  return current;
}

const sha = (b: Uint8Array) => createHash('sha256').update(b).digest('hex');

live('live bank: login end to end', () => {
  jest.setTimeout(60_000);

  it('binds a new install, logs in, replays with the same key, re-logs after SESSION_EXPIRED', async () => {
    const rec = recordingFetch();
    const store = new MemoryStore();
    const services = await bootstrap({
      baseUrl: BANK!,
      store,
      crypto: nodeCrypto,
      fetchImpl: rec.impl,
    });
    expect(services.demo?.demo).toBe(true);
    const { credential } = services;
    expect(credential.deviceSecretSha256).toBe(sha(base64UrlDecode(credential.deviceSecret)));
    expect(credential.deviceSecretSha256).toMatch(/^[0-9a-f]{64}$/);

    // A new install: the bank asks for a binding.
    const first = await services.flow.login('marina', '2468');
    expect(first.kind).toBe('needs_binding');

    const bound = await passChallenge(services, await services.flow.bind('marina', '2468'));
    expect(bound.kind).toBe('home');
    const me = await services.client.me();
    expect(me.handle).toBe('marina');
    expect(typeof me.balance_brl).toBe('string');

    // The secret leaves only on the binding call; login sends only the digest.
    for (const call of rec.calls) {
      const body = call.body ?? '';
      if (call.url.endsWith('/v1/bindings')) {
        expect(body).toContain(credential.deviceSecret);
        expect(body).not.toContain('device_secret_sha256');
      } else {
        expect(body).not.toContain(credential.deviceSecret);
      }
      if (call.url.endsWith('/v1/sessions')) {
        expect(JSON.parse(body).device_secret_sha256).toBe(credential.deviceSecretSha256);
        expect(JSON.parse(body).device_secret).toBeUndefined();
      }
      // Every state-changing call carries a UUID Idempotency-Key.
      if (call.method === 'POST') {
        expect(call.headers['Idempotency-Key']).toMatch(/^[0-9a-f-]{36}$/);
      }
      // No orchestrator or operator key on the wire.
      expect(JSON.stringify(call.headers)).not.toMatch(
        new RegExp(['aao', 'aaop'].map((k) => `${k}_`).join('|')),
      );
    }

    await services.flow.signOut();
    expect(services.client.session.current).toBeNull();

    // Bound install: login again.
    const before = rec.calls.length;
    const second = await passChallenge(services, await services.flow.login('marina', '2468'));
    expect(second.kind).toBe('home');
    const loginCall = rec.calls.slice(before).find((c) => c.url.endsWith('/v1/sessions'))!;
    const loginKey = loginCall.headers['Idempotency-Key'];

    // Same action again (the 503 screen's retry): same key, same bytes.
    // A bound install with no risk signal logs in without a challenge (policy-v1).
    expect(rec.calls.slice(before)).toHaveLength(1);
    {
      const n = rec.calls.length;
      const replay = await services.flow.retryLast();
      expect(replay.kind).toBe('home');
      const again = rec.calls[n]!;
      expect(again.headers['Idempotency-Key']).toBe(loginKey);
      expect(again.body).toBe(loginCall.body);
      expect(again.replayed).toBe('true');

      // Log out, then replay that login: 401 SESSION_EXPIRED, so a new key and a new session.
      await services.flow.signOut();
      const m = rec.calls.length;
      const relog = await services.flow.retryLast();
      expect(relog.kind).toBe('home');
      const tail = rec.calls.slice(m);
      expect(tail[0]!.headers['Idempotency-Key']).toBe(loginKey);
      expect(tail[0]!.status).toBe(401);
      expect(tail[1]!.headers['Idempotency-Key']).not.toBe(loginKey);
      expect(tail[1]!.body).toBe(loginCall.body);
      expect(tail[1]!.status).toBe(200);
    }
  });

  it('wrong password maps to copy, never a raw code', async () => {
    const rec = recordingFetch();
    const services = await bootstrap({
      baseUrl: BANK!,
      store: new MemoryStore(),
      crypto: nodeCrypto,
      fetchImpl: rec.impl,
    });
    const bound = await passChallenge(services, await services.flow.bind('joao', '2468'));
    expect(bound.kind).toBe('home');
    await services.flow.signOut();
    const wrong = await services.flow.login('joao', '0000');
    expect(wrong.kind).toBe('error');
    if (wrong.kind === 'error') {
      expect(describeError(wrong.error, 'login')).toEqual({
        title: 'chal.password.wrong',
        params: { n: 2 },
      });
    }
  });
});

liveDown('live bank without an orchestrator: calm 503', () => {
  it('a binding answers unavailable, and the retry resends the same key and body', async () => {
    const rec = recordingFetch();
    const services = await bootstrap({
      baseUrl: BANK_DOWN!,
      store: new MemoryStore(),
      crypto: nodeCrypto,
      fetchImpl: rec.impl,
    });
    expect(await services.flow.login('pedro', '2468')).toEqual({ kind: 'needs_binding' });
    const n = rec.calls.length;
    expect((await services.flow.bind('pedro', '2468')).kind).toBe('unavailable');
    expect((await services.flow.retryLast()).kind).toBe('unavailable');
    const binds = rec.calls.slice(n);
    expect(binds).toHaveLength(2);
    expect(binds.map((c) => c.status)).toEqual([503, 503]);
    expect(binds[1]!.headers['Idempotency-Key']).toBe(binds[0]!.headers['Idempotency-Key']);
    expect(binds[1]!.body).toBe(binds[0]!.body);
  });
});
