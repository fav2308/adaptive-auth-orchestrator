import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import type { AppSignalsV1 } from '../signals/appSignals';
import { scriptedFetch, uuidSequence } from '../test/fakes';
import { PixFlow } from '../flow/pixFlow';
import { bankPixSender, BURST_KEY, PixBurst, type PixSender } from './pixBurst';

const SIGNALS: AppSignalsV1 = {
  schema_version: 'app-signals-v1',
  source: 'scenario',
  scenario: 'pix_burst',
  collected_at: '2026-12-23T12:00:00.000Z',
};

describe('pix_burst', () => {
  it('sends N Pix, one interval apart, reporting each result', async () => {
    const sender: PixSender = { send: jest.fn(async () => 'completed' as const) };
    const sleep = jest.fn(async () => undefined);
    const onResult = jest.fn();
    const burst = new PixBurst({
      sender,
      clock: () => 7,
      count: 3,
      intervalMs: 20,
      sleep,
      onResult,
    });
    const results = await burst.run();
    expect(results).toHaveLength(3);
    expect(sleep).toHaveBeenCalledTimes(2);
    expect(sleep).toHaveBeenCalledWith(20);
    expect(onResult).toHaveBeenLastCalledWith(
      { at: 7, amount: '700.00', outcome: 'completed' },
      3,
      3,
    );
  });

  it('stops when asked, also while waiting', async () => {
    let burst: PixBurst | null = null;
    const sender: PixSender = { send: async () => 'in_review' };
    burst = new PixBurst({
      sender,
      clock: () => 0,
      sleep: async () => burst!.stop(),
    });
    expect(await burst.run()).toHaveLength(1);
    expect(burst.total).toBe(5);
  });

  it('stop ends the real wait at once', async () => {
    jest.useFakeTimers();
    const burst = new PixBurst({ sender: { send: async () => 'completed' }, clock: () => 0 });
    const done = burst.run();
    await jest.advanceTimersByTimeAsync(0);
    burst.stop();
    expect(await done).toHaveLength(1);
    expect(jest.getTimerCount()).toBe(0);
    jest.useRealTimers();
  });

  it('the real wait elapses between Pix', async () => {
    jest.useFakeTimers();
    const sent = jest.fn(async () => 'completed' as const);
    const burst = new PixBurst({
      sender: { send: sent },
      clock: () => 0,
      count: 2,
      intervalMs: 1000,
    });
    const done = burst.run();
    await jest.advanceTimersByTimeAsync(1000);
    expect(await done).toHaveLength(2);
    jest.useRealTimers();
  });

  it('the bank sender: the real Pix path, one key per Pix, always tagged pix_burst', async () => {
    const reply = { status: 200, body: { status: 'challenge_required' } };
    const { impl, calls } = scriptedFetch([reply, reply, new Error('down'), new Error('down')]);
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
      sleep: async () => undefined,
    });
    const build = jest.fn(async () => SIGNALS);
    const pix = new PixFlow({ client, uuid: uuidSequence(), signals: { build } });
    const sender = bankPixSender(pix);
    expect(await sender.send('700.00')).toBe('challenge_required');
    expect(await sender.send('700.00')).toBe('challenge_required');
    expect(await sender.send('700.00')).toBe('error');
    const keys = calls.map((c) => c.headers['Idempotency-Key']);
    expect(new Set(keys.slice(0, 2)).size).toBe(2);
    expect(JSON.parse(calls[0]!.body!)).toEqual({
      key: BURST_KEY,
      amount_brl: '700.00',
      app_signals: SIGNALS,
    });
    expect(calls[0]!.url).toBe('http://bank.test/v1/pix');
    // The scenario tag is fixed, whatever the panel shows meanwhile.
    expect(build).toHaveBeenCalledWith('pix', { id: 'pix_burst' });

    const { impl: impl2, calls: calls2 } = scriptedFetch([
      { status: 422, body: { error: 'INVALID_APP_SIGNALS', fields: ['app_signals'] } },
      reply,
    ]);
    const client2 = new BankClient({ baseUrl: 'http://bank.test', session, fetchImpl: impl2 });
    const pix2 = new PixFlow({ client: client2, uuid: uuidSequence(), signals: { build } });
    // Refused signals: resent once under a new key, still tagged pix_burst (rebuilt fresh,
    // never bare: an untagged burst Pix would read as a real one, QA 5.7 m8).
    expect(await bankPixSender(pix2).send('1.00')).toBe('challenge_required');
    expect(JSON.parse(calls2[1]!.body!).app_signals).toEqual(SIGNALS);
    expect(build).toHaveBeenLastCalledWith('pix', { id: 'pix_burst' });
    expect(calls2[1]!.headers['Idempotency-Key']).not.toBe(calls2[0]!.headers['Idempotency-Key']);

    // Refused again: no third send, and never an untagged one.
    const refused = {
      status: 422,
      body: { error: 'INVALID_APP_SIGNALS', fields: ['app_signals'] },
    };
    const { impl: impl3, calls: calls3 } = scriptedFetch([refused, refused]);
    const client3 = new BankClient({ baseUrl: 'http://bank.test', session, fetchImpl: impl3 });
    const pix3 = new PixFlow({ client: client3, uuid: uuidSequence(), signals: { build } });
    expect(await bankPixSender(pix3).send('1.00')).toBe('error');
    expect(calls3).toHaveLength(2);
    for (const c of calls3) expect(JSON.parse(c.body!).app_signals).toEqual(SIGNALS);
  });
});
