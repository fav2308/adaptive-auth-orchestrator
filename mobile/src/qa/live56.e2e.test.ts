/**
 * @jest-environment node
 *
 * QA 5.6: the app's real signal builder (simulated sensors that hand it a precise coordinate
 * and an SSID, as the OS does), its bank client and auth flow, against a running bank
 * (BANK_DEMO=true) and orchestrator (memory mode, AAO_DEMO_SCENARIOS=true,
 * AAO_SHADOW_SCORING=true, AAO_INSPECT_ENABLED=true). Opt-in: skipped unless
 * ORLA_E2E_BANK_URL and ORLA_E2E_ORCH_URL are set. Everything SYNTHETIC.
 */
import { request as httpRequest } from 'node:http';

import { bankPixSender } from '../demo/pixBurst';
import type { FlowOutcome } from '../flow/authFlow';
import { bootstrap } from '../flow/bootstrap';
import { CadenceRecorder } from '../signals/cadence';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';
import { fakeSensors, RAW_FIX, RAW_SSID } from '../test/sensors';

const BANK = process.env.ORLA_E2E_BANK_URL;
const ORCH = process.env.ORLA_E2E_ORCH_URL;
const live = BANK && ORCH ? describe : describe.skip;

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
  body: string;
  status: number;
  answer: string;
}

function recordingFetch() {
  const calls: Call[] = [];
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = await nodeFetch(String(input), init);
    const answer = await res.text();
    calls.push({
      url: String(input),
      body: (init?.body as string | undefined) ?? '',
      status: res.status,
      answer,
    });
    return { ...res, json: async () => JSON.parse(answer), text: async () => answer } as Response;
  }) as typeof fetch;
  return { impl, calls };
}

async function pass(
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
      current = await services.flow.attempt(c, flowToken, origin, c.demo_otp_code ?? '123456');
    } else if (challenge.factor === 'transactional_password') {
      current = await services.flow.attempt(challenge, flowToken, origin, '2468');
    } else {
      current = await services.flow.attempt(challenge, flowToken, origin, 'capture-demo-ok');
    }
  }
  return current;
}

/** The person types the 4-digit password and taps a few times, as on LOG-11. */
function typeAndTap(services: Awaited<ReturnType<typeof bootstrap>>) {
  const now = Date.now();
  const rec = new CadenceRecorder();
  [0, 210, 380, 640].forEach((dt, i) => rec.change(i, i + 1, now - 2000 + dt));
  services.signals.typing.commit(rec.snapshot('password'), now - 1000);
  [0, 400, 900, 1500].forEach((dt) => services.signals.touch.tap(now - 3000 + dt));
}

live('live 5.6: app_signals through the bank to the orchestrator', () => {
  jest.setTimeout(120_000);

  it('device and scenario signals are accepted (no 422) and only derived values travel', async () => {
    const rec = recordingFetch();
    const store = new MemoryStore();
    await seedOnboarded(store);
    const sensors = fakeSensors();
    const services = await bootstrap({
      baseUrl: BANK!,
      store,
      crypto: nodeCrypto,
      fetchImpl: rec.impl,
      sensors: sensors.ports,
    });
    expect(services.demoEnabled).toBe(true);

    typeAndTap(services);
    expect((await services.flow.login('ana', '2468')).kind).toBe('needs_binding');
    typeAndTap(services);
    const bound = await pass(services, await services.flow.bind('ana', '2468'));
    expect(bound.kind).toBe('home');

    const pix = bankPixSender(services.client, services.signals.builder, services.uuid);
    expect(await pix.send('12.34')).not.toBe('error');

    for (const id of ['travel', 'new_wifi', 'sim_swap', 'pix_burst'] as const) {
      await services.scenarios.activate(id);
      await services.flow.signOut();
      typeAndTap(services);
      const out = await pass(services, await services.flow.login('ana', '2468'));
      expect([id, out.kind]).toEqual([id, 'home']);
      expect(await pix.send('10.00')).not.toBe('error');
    }
    await services.scenarios.off();

    // Nothing sent with app_signals was refused.
    const withSignals = rec.calls.filter((c) => c.body.includes('app_signals'));
    expect(withSignals.length).toBeGreaterThanOrEqual(10);
    for (const c of withSignals) {
      expect([c.url, c.status]).not.toEqual([c.url, 422]);
      const body = JSON.parse(c.body);
      expect(Object.keys(body.app_signals).sort()).toEqual(
        expect.arrayContaining(['schema_version', 'source', 'collected_at']),
      );
    }
    // Raw readings never on the wire.
    const wire = rec.calls.map((c) => c.body).join('\n');
    for (const raw of [
      String(RAW_FIX.latitude),
      String(RAW_FIX.longitude),
      RAW_SSID,
      '-23.5',
      '-46.6',
    ]) {
      expect(wire).not.toContain(raw);
    }
    // The install salt never leaves the phone (base64url in the store, or as hex).
    const salt = (await store.get('orla.wifi_salt'))!;
    expect(salt).toBeTruthy();
    expect(wire).not.toContain(salt);
    expect(wire).not.toContain(Buffer.from(salt, 'base64url').toString('hex'));
    const first = JSON.parse(withSignals[0]!.body).app_signals;
    expect(first.source).toBe('device');
    expect(first.geo).toEqual({ geohash: '6gycf', permission: 'granted' });
    expect(first.network.wifi_hash).toMatch(/^[0-9a-f]{16}$/);
    expect(first.typing).toMatchObject({ field: 'password', sample_size: 3 });

    // The orchestrator's audit keeps only the marker of app_signals.
    const events = (await services.client.demoEvents()) ?? [];
    expect(events.length).toBeGreaterThanOrEqual(10);
    const scenarios = new Set(events.map((e) => e.scenario));
    for (const id of ['travel', 'new_wifi', 'sim_swap', 'pix_burst']) {
      expect(scenarios.has(id)).toBe(true);
    }
    const sentHashes = withSignals
      .map((c) => JSON.parse(c.body).app_signals)
      .flatMap((s) => [s.geo?.geohash, s.network?.wifi_hash])
      .filter((v): v is string => typeof v === 'string');
    for (const e of events) {
      const res = await nodeFetch(`${ORCH}/inspect/api/decisions/${e.event_id}`);
      expect(res.status).toBe(200);
      const text = await res.text();
      const entries = JSON.parse(text) as Record<string, unknown>[];
      const markers = JSON.stringify(entries).match(/"app_signals":\{[^}]*\}/g) ?? [];
      expect(markers.length).toBeGreaterThan(0);
      for (const m of markers) {
        const obj = JSON.parse(m.slice('"app_signals":'.length));
        expect(Object.keys(obj).sort()).toEqual(['scenario', 'schema_version', 'source']);
        expect(obj.scenario).toBe(e.scenario);
      }
      for (const h of sentHashes) {
        // The geohash never reaches the audit; the Wi-Fi hash only as network_id `wifi:<hash>`.
        expect(text.replace(/"wifi:[0-9a-f]{16}"/g, '')).not.toContain(h);
      }
      expect(text).not.toContain('interval_mean_ms');
      expect(text).not.toContain(RAW_SSID);
    }
  });

  it('a phone clock 60 s ahead: the client validator passes it, the bank answers 422', async () => {
    const rec = recordingFetch();
    const store = new MemoryStore();
    await seedOnboarded(store);
    const services = await bootstrap({
      baseUrl: BANK!,
      store,
      crypto: nodeCrypto,
      fetchImpl: rec.impl,
      sensors: fakeSensors().ports,
      clock: () => Date.now() + 60_000,
    });
    const out = await services.flow.bind('lucia', '2468');
    const call = rec.calls.find((c) => c.url.endsWith('/v1/bindings'))!;
    expect(call.body).toContain('app_signals');
    // Documents finding: the login fails because of the signals (ADR-0052 §5 says they never do).
    expect([call.status, call.answer]).toEqual([
      422,
      expect.stringContaining('INVALID_APP_SIGNALS'),
    ]);
    expect(out.kind).toBe('error');
  });
});
