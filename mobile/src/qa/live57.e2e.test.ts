/**
 * @jest-environment node
 *
 * QA 5.7: the app's real `PixFlow`, bank client, signal builder and `HeldPoller` against a
 * running bank (BANK_DEMO=true) and orchestrator (memory mode, AAO_DEMO_SCENARIOS=true,
 * AAO_SHADOW_SCORING=true, AAO_INSPECT_ENABLED=true). Opt-in: skipped unless
 * ORLA_E2E_BANK_URL, ORLA_E2E_ORCH_URL and ORLA_E2E_ANALYST_KEY (the orchestrator's public
 * synthetic analyst key, see the root README; kept out of `src/` so the no-keys check of the
 * app stays strict) are set. Everything SYNTHETIC.
 *
 * Each customer is bound once (a fresh install) and kept for the file: ana (allow, retry,
 * 422, limit), marina (step-up), lucia (10-day account: held Pix, ADR-0028).
 */
import { createHash } from 'node:crypto';
import { request as httpRequest } from 'node:http';

import type { ActionResult, Operation, Statement } from '../api/types';
import type { FlowOutcome } from '../flow/authFlow';
import { bootstrap } from '../flow/bootstrap';
import { HeldPoller } from '../flow/heldPoller';
import { finalOutcome, PixFlow, type PixOutcome } from '../flow/pixFlow';
import { toCents } from '../format/money';
import { CadenceRecorder } from '../signals/cadence';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';
import { fakeSensors, RAW_FIX, RAW_SSID } from '../test/sensors';

const BANK = process.env.ORLA_E2E_BANK_URL;
const ORCH = process.env.ORLA_E2E_ORCH_URL;
const ANALYST = process.env.ORLA_E2E_ANALYST_KEY;
const live = BANK && ORCH && ANALYST ? describe : describe.skip;
const KEY = '6d0c5c3e-0b1a-4c5e-9f00-0000000b0057';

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

interface Call {
  url: string;
  method: string;
  key: string | null;
  body: string;
  status: number;
  answer: string;
}

/** Records every call; `loseNext(n)` runs the next n Pix sends at the bank and drops the answer. */
function recordingFetch() {
  const calls: Call[] = [];
  let lose = 0;
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = await nodeFetch(String(input), init);
    const answer = await res.text();
    const headers = (init?.headers ?? {}) as Record<string, string>;
    calls.push({
      url: String(input),
      method: init?.method ?? 'GET',
      key: headers['Idempotency-Key'] ?? null,
      body: (init?.body as string | undefined) ?? '',
      status: res.status,
      answer,
    });
    if (lose > 0 && String(input).endsWith('/v1/pix') && init?.method === 'POST') {
      lose -= 1;
      throw new TypeError('Network request failed'); // the bank ran it; the answer is lost
    }
    return { ...res, json: async () => JSON.parse(answer), text: async () => answer } as Response;
  }) as typeof fetch;
  return {
    impl,
    calls,
    loseNext(n: number) {
      lose = n;
    },
  };
}

type Services = Awaited<ReturnType<typeof bootstrap>>;

async function pass(services: Services, outcome: FlowOutcome): Promise<FlowOutcome> {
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
      current = await services.flow.attempt(c, flowToken, origin, c.demo_otp_code ?? '123456');
    } else if (challenge.factor === 'transactional_password') {
      current = await services.flow.attempt(challenge, flowToken, origin, '2468');
    } else {
      current = await services.flow.attempt(challenge, flowToken, origin, 'capture-demo-ok');
    }
  }
  return current;
}

function typeAndTap(services: Services) {
  const now = Date.now();
  const rec = new CadenceRecorder();
  [0, 210, 380, 640].forEach((dt, i) => rec.change(i, i + 1, now - 2000 + dt));
  services.signals.typing.commit(rec.snapshot('password'), now - 1000);
  [0, 400, 900, 1500].forEach((dt) => services.signals.touch.tap(now - 3000 + dt));
}

interface Customer {
  services: Services;
  rec: ReturnType<typeof recordingFetch>;
}

async function signIn(handle: string): Promise<Customer> {
  const rec = recordingFetch();
  const store = new MemoryStore();
  await seedOnboarded(store);
  const services = await bootstrap({
    baseUrl: BANK!,
    store,
    crypto: nodeCrypto,
    fetchImpl: rec.impl,
    sensors: fakeSensors().ports,
  });
  typeAndTap(services);
  const bound = await pass(services, await services.flow.bind(handle, '2468'));
  expect([handle, bound.kind]).toEqual([handle, 'home']);
  return { services, rec };
}

/** The send as the review screen does it: pick, amount, confirm (first answer only). */
async function sendPix(pix: PixFlow, amount: string, key = KEY): Promise<PixOutcome> {
  pix.start();
  const found = await pix.lookup(key);
  if (found.kind !== 'found') throw new Error(`lookup: ${found.kind}`);
  pix.choose(key, found.recipient);
  pix.setAmount(amount);
  return pix.confirm();
}

/** PIX-22 as the person passes it: OTP 123456 (after the dispatch), password 2468, face. */
async function through(pix: PixFlow, outcome: PixOutcome): Promise<PixOutcome> {
  let current = outcome;
  for (let i = 0; i < 4 && current.kind === 'challenge'; i += 1) {
    let c = current.challenge;
    if (c.factor.startsWith('otp') && !c.dispatched) {
      const sent = await pix.dispatch(c);
      if (sent.kind !== 'challenge') return sent;
      c = sent.challenge;
    }
    const answer = c.factor.startsWith('otp')
      ? '123456'
      : c.factor === 'transactional_password'
        ? '2468'
        : 'capture-demo-ok';
    current = await pix.attempt(c, answer);
  }
  return current;
}

/** RFC 4122 v5 (SHA-1), as the bank derives event_id from the Idempotency-Key. */
function uuid5(namespace: string, name: string): string {
  const ns = Buffer.from(namespace.replace(/-/g, ''), 'hex');
  const hash = createHash('sha1').update(ns).update(name, 'utf8').digest();
  hash[6] = (hash[6]! & 0x0f) | 0x50;
  hash[8] = (hash[8]! & 0x3f) | 0x80;
  const h = hash.subarray(0, 16).toString('hex');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}
const BANK_NS = '6f726c61-6261-6e6b-8000-000000005500';

async function verdict(eventId: string, value: 'legitimate' | 'fraud'): Promise<number> {
  const res = await nodeFetch(`${ORCH}/ops/reviews/${eventId}/verdict`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${ANALYST}`,
      'Content-Type': 'application/json',
      'Idempotency-Key': `qa57-${eventId}-${value}`,
    },
    body: JSON.stringify({ verdict: value }),
  });
  return res.status;
}

const pixOutLines = (s: Statement, opId: string) =>
  s.lines.filter((l) => l.operation_id === opId && l.kind === 'pix_out');

const pixPosts = (rec: Customer['rec']) =>
  rec.calls.filter((c) => c.method === 'POST' && c.url.endsWith('/v1/pix'));

live('live 5.7: Pix through PixFlow, the bank and the orchestrator', () => {
  jest.setTimeout(180_000);
  let ana: Customer;
  let marina: Customer;
  let lucia: Customer;

  beforeAll(async () => {
    ana = await signIn('ana');
    marina = await signIn('marina');
    lucia = await signIn('lucia');
  });

  it('allow (after the Pix floor password): booked once, the balance moves by the exact cents', async () => {
    const before = await ana.services.client.statement();
    const first = await sendPix(ana.services.pix, '12.34');
    // policy-v5: every Pix carries the LOW floor (SECURITY_FLOOR_APPLIED), so a plain allow
    // comes after the transactional password.
    expect(['sent', 'challenge']).toContain(first.kind);
    const out = await through(ana.services.pix, first);
    expect(out.kind).toBe('sent');
    const op = (out as Extract<PixOutcome, { kind: 'sent' }>).operation;
    const after = await ana.services.client.statement();
    expect(toCents(before.balance_brl) - toCents(after.balance_brl)).toBe(1234);
    expect(pixOutLines(after, op.operation_id)).toHaveLength(1);
    expect(ana.services.pix.recents.map((r) => r.key)).toEqual([KEY]);
    // Raw readings never on the wire, nor the recipient key in a URL.
    const wire = ana.rec.calls.map((c) => `${c.url}\n${c.body}`).join('\n');
    for (const raw of [String(RAW_FIX.latitude), String(RAW_FIX.longitude), RAW_SSID]) {
      expect(wire).not.toContain(raw);
    }
    expect(ana.rec.calls.map((c) => c.url).join('\n')).not.toContain(KEY);
  });

  it('idempotent retry: answers lost twice, "Tentar de novo" resends the same key and bytes, one booking', async () => {
    const pix = ana.services.pix;
    const before = await ana.services.client.statement();
    const n0 = pixPosts(ana.rec).length;
    // The client retries a network error itself (maxAttempts 2, same key): lose 4 answers so
    // the person sees "no answer" twice.
    ana.rec.loseNext(4);
    expect((await sendPix(pix, '7.77')).kind).toBe('unconfirmed');
    expect(pix.awaitingAnswer).toBe(true);
    expect((await pix.confirm()).kind).toBe('unconfirmed');
    const answered = await pix.confirm();
    expect(answered.kind).not.toBe('unconfirmed');
    const sends = pixPosts(ana.rec).slice(n0);
    expect(sends).toHaveLength(5);
    expect(new Set(sends.map((c) => c.key)).size).toBe(1);
    expect(new Set(sends.map((c) => c.body)).size).toBe(1);
    expect(sends.every((c) => c.status === 200)).toBe(true);
    // Every try saw the same operation (the bank ran it once and replayed it).
    const ops = new Set(
      sends.map((c) => (JSON.parse(c.answer) as ActionResult).operation?.operation_id),
    );
    expect(ops.size).toBe(1);
    const done = await through(pix, answered);
    expect(done.kind).toBe('sent');
    const op = (done as Extract<PixOutcome, { kind: 'sent' }>).operation;
    const after = await ana.services.client.statement();
    expect(toCents(before.balance_brl) - toCents(after.balance_brl)).toBe(777);
    expect(pixOutLines(after, op.operation_id)).toHaveLength(1);
    expect(after.lines.length - before.lines.length).toBe(1);
  });

  it('a double tap on "Enviar Pix" (two confirms before the first answer) is one Pix decision', async () => {
    const pix = ana.services.pix;
    const n0 = pixPosts(ana.rec).length;
    pix.start();
    const found = await pix.lookup(KEY);
    if (found.kind !== 'found') throw new Error('lookup');
    pix.choose(KEY, found.recipient);
    pix.setAmount('1.11');
    const [a, b] = await Promise.all([pix.confirm(), pix.confirm()]);
    const sends = pixPosts(ana.rec).slice(n0);
    const ops = new Set(
      sends.map((c) => (JSON.parse(c.answer) as ActionResult).operation?.operation_id),
    );
    // eslint-disable-next-line no-console
    console.log(
      'QA57 double tap:',
      a.kind,
      b.kind,
      'keys',
      new Set(sends.map((c) => c.key)).size,
      'operations',
      ops.size,
    );
    // Evidence for finding M1: two keys, two operations at the bank (two Pix if both pass).
    expect(new Set(sends.map((c) => c.key)).size).toBe(2);
    expect(ops.size).toBe(2);
    // Passing both challenges books R$ 1,11 twice.
    const before = await ana.services.client.statement();
    await through(pix, a);
    await through(pix, b);
    const after = await ana.services.client.statement();
    // eslint-disable-next-line no-console
    console.log(
      'QA57 double tap booked (cents):',
      toCents(before.balance_brl) - toCents(after.balance_brl),
    );
  });

  it('422 INVALID_APP_SIGNALS: the first key booked nothing, one resend under a new key books once', async () => {
    const { client } = ana.services;
    const real = ana.services.signals.builder;
    // Signals collected 10 minutes ago (stale): the bank refuses them with 422.
    const stale = {
      build: async (...args: Parameters<typeof real.build>) => {
        const built = await real.build(...args);
        return built
          ? { ...built, collected_at: new Date(Date.now() - 10 * 60_000).toISOString() }
          : built;
      },
    };
    const pix = new PixFlow({ client, uuid: () => nodeCrypto.randomUUID(), signals: stale });
    const before = await client.statement();
    const n0 = pixPosts(ana.rec).length;
    const first = await sendPix(pix, '4.56');
    const [refused, resent, extra] = pixPosts(ana.rec).slice(n0);
    expect(extra).toBeUndefined();
    expect(refused!.status).toBe(422);
    expect(refused!.answer).toContain('INVALID_APP_SIGNALS');
    expect(refused!.body).toContain('app_signals');
    expect(resent!.status).toBe(200);
    expect(resent!.body).not.toContain('app_signals');
    expect(resent!.key).not.toBe(refused!.key);
    const out = await through(pix, first);
    expect(out.kind).toBe('sent');
    const after = await client.statement();
    expect(after.lines.length - before.lines.length).toBe(1);
    expect(toCents(before.balance_brl) - toCents(after.balance_brl)).toBe(456);
    expect(after.operations.length - before.operations.length).toBe(1);
    // The refused key booked nothing: sent again (same key, same bytes) it is refused again,
    // never replayed, and no decision exists under its event id.
    const again = await client
      .pix({ key: refused!.key!, body: JSON.parse(refused!.body), json: refused!.body })
      .then(() => 'booked')
      .catch((e: { code?: string }) => e.code);
    expect(again).toBe('INVALID_APP_SIGNALS');
    const audit = await nodeFetch(`${ORCH}/inspect/api/decisions/${uuid5(BANK_NS, refused!.key!)}`);
    expect(audit.status).toBe(404);
    const resentAudit = await nodeFetch(
      `${ORCH}/inspect/api/decisions/${uuid5(BANK_NS, resent!.key!)}`,
    );
    expect(resentAudit.status).toBe(200);
  });

  it('limit refusal: above the per-Pix limit is a 422 PIX_LIMIT_EXCEEDED, nothing booked', async () => {
    const limits = await ana.services.client.pixLimits();
    expect(limits.day.per_pix_brl).toBe('5000.00');
    const before = await ana.services.client.statement();
    const out = await sendPix(ana.services.pix, '5000.01');
    expect(out.kind).toBe('over_limit');
    expect(ana.services.pix.awaitingAnswer).toBe(false);
    const after = await ana.services.client.statement();
    expect(after.lines.length).toBe(before.lines.length);
    expect(after.operations.length).toBe(before.operations.length);
    expect(after.balance_brl).toBe(before.balance_brl);
  });

  it('step-up: OTP 123456 through the challenge relay completes the Pix once', async () => {
    const { services } = marina;
    await services.scenarios.activate('travel');
    const before = await services.client.statement();
    let out = await sendPix(services.pix, '2500.00');
    await services.scenarios.off();
    expect(out.kind).toBe('challenge');
    let challenge = (out as Extract<PixOutcome, { kind: 'challenge' }>).challenge;
    expect(challenge.factor.startsWith('otp')).toBe(true);
    expect(challenge.masked_phone ?? null).toBeNull(); // the first answer carries none
    out = await services.pix.dispatch(challenge);
    expect(out.kind).toBe('challenge');
    challenge = (out as Extract<PixOutcome, { kind: 'challenge' }>).challenge;
    expect(challenge.masked_phone).toBe('(11) •••••-0001');
    // A wrong code first: still the same challenge, one attempt fewer.
    const wrong = await services.pix.attempt(challenge, '000000');
    expect(wrong.kind).toBe('challenge');
    out = await services.pix.attempt(challenge, '123456');
    expect(out.kind).toBe('sent');
    const op = (out as Extract<PixOutcome, { kind: 'sent' }>).operation;
    const after = await services.client.statement();
    expect(pixOutLines(after, op.operation_id)).toHaveLength(1);
    expect(toCents(before.balance_brl) - toCents(after.balance_brl)).toBe(250000);
    // No full phone anywhere on the wire.
    const wire = marina.rec.calls.map((c) => c.answer).join('\n');
    expect(wire).not.toMatch(/\+55\d{10,11}/);
    expect(wire).not.toContain('555000001');
  });

  it('held: reserved from the balance, polled with the real HeldPoller to denied, then released', async () => {
    const { services, rec } = lucia;
    const start = await services.client.statement();

    /** One held Pix of a 10-day-old account (above R$ 3,000 in 24 h, ADR-0028) to its end. */
    const holdAndDecide = async (value: 'legitimate' | 'fraud') => {
      const out = await through(services.pix, await sendPix(services.pix, '3100.00'));
      expect(out.kind).toBe('held');
      const held = (out as Extract<PixOutcome, { kind: 'held' }>).operation;
      const key = pixPosts(rec).at(-1)!.key!;
      expect(held.review_deadline).toBeTruthy();
      const before = await services.client.statement();
      expect(before.operations.find((o) => o.operation_id === held.operation_id)?.status).toBe(
        'in_review',
      );
      const reads: Operation[] = [];
      const poller = new HeldPoller({
        read: () => services.pix.refresh(held.operation_id),
        onRead: (op) => reads.push(op),
        firstMs: 200,
        maxMs: 800,
      });
      const running = poller.run();
      await new Promise((r) => setTimeout(r, 700));
      expect(reads.length).toBeGreaterThan(0);
      expect(reads.every((r) => r.status === 'in_review')).toBe(true);
      expect(await verdict(uuid5(BANK_NS, key), value)).toBe(201);
      expect(await running).toBe('final');
      const after = await services.client.statement();
      return { held, before, after, final: finalOutcome(reads.at(-1)!), reads: reads.length };
    };

    const denied = await holdAndDecide('fraud');
    // Reserved while held, given back when denied (PIX-24 C).
    expect(toCents(start.balance_brl) - toCents(denied.before.balance_brl)).toBe(310000);
    expect(denied.final).toMatchObject({ kind: 'denied', variant: 'c' });
    expect(denied.after.balance_brl).toBe(start.balance_brl);

    const released = await holdAndDecide('legitimate');
    expect(toCents(start.balance_brl) - toCents(released.before.balance_brl)).toBe(310000);
    expect(released.final).toMatchObject({ kind: 'sent', released: true });
    // Released: the hold became the Pix; the balance does not move again.
    expect(released.after.balance_brl).toBe(released.before.balance_brl);
    const lines = released.after.lines.filter((l) => l.operation_id === released.held.operation_id);
    expect(lines.reduce((sum, l) => sum + toCents(l.amount_brl), 0)).toBe(-310000);
    // eslint-disable-next-line no-console
    console.log('QA57 held reads:', denied.reads, released.reads, JSON.stringify(lines));
  });

  it('a stopped poller makes no further reads; an unknown operation ends as gone (404)', async () => {
    const { services } = lucia;
    let n = 0;
    const p = new HeldPoller({
      read: () => {
        n += 1;
        return services.pix.refresh('00000000-0000-4000-8000-000000000000');
      },
      onRead: () => undefined,
      firstMs: 50,
    });
    const r = p.run();
    p.stop();
    expect(await r).toBe('stopped');
    await new Promise((res) => setTimeout(res, 300));
    expect(n).toBe(0);
    const g = new HeldPoller({
      read: () => services.pix.refresh('00000000-0000-4000-8000-000000000000'),
      onRead: () => undefined,
      firstMs: 10,
    });
    expect(await g.run()).toBe('gone');
  });

  it('lookups answer masked data only', () => {
    const lookups = ana.rec.calls.filter((c) => c.url.endsWith('/v1/pix/keys/lookup'));
    expect(lookups.length).toBeGreaterThan(0);
    for (const l of lookups) {
      const r = JSON.parse(l.answer) as { masked_document: string; masked_key: string };
      expect(r.masked_document).toMatch(/[*•]/);
      expect(r.masked_key).toMatch(/[*•]/);
    }
  });
});
