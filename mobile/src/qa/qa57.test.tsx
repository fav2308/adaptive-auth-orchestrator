/**
 * QA 5.7: money entry, Pix idempotency, held polling, outcome routing, tabs. Each
 * `test.failing` is a confirmed bug or a spec deviation; it turns green (and must become a
 * plain `it`) once fixed. Everything SYNTHETIC.
 */
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { BackHandler, Platform } from 'react-native';

import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import type { ActionResult, Operation, Recipient, Statement } from '../api/types';
import { loadOrCreateCredential, saveAccount } from '../device/credential';
import { HeldPoller } from '../flow/heldPoller';
import { finalOutcome, PixFlow, pixOutcome } from '../flow/pixFlow';
import { formatBRL, toCents } from '../format/money';
import { I18nProvider } from '../i18n/I18nProvider';
import { pixOutLast24hCents } from '../pix/activity';
import { Root } from '../Root';
import { fakeBank } from '../test/bank';
import { MemoryStore, nodeCrypto, seedOnboarded, uuidSequence } from '../test/fakes';
import {
  AmountInput,
  digitsToMoney,
  MAX_AMOUNT_DIGITS,
  normalizeDigits,
  parsePastedAmount,
} from '../ui/AmountInput';

jest.mock('expo-font', () => ({ useFonts: () => [true, null] }));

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
  created_at: '2026-12-23T15:00:00Z',
  review_deadline: null,
  result: null,
  details: { recipient_name: 'João S.' },
};

// --- (1) money: the cents-first pad and paste -------------------------------------------

describe('QA 5.7 amount entry', () => {
  it('wire amounts are exact strings (no float), from empty to the maximum', () => {
    expect(digitsToMoney('')).toBe('0.00');
    expect(digitsToMoney('5')).toBe('0.05');
    expect(digitsToMoney('000123')).toBe('1.23');
    expect(digitsToMoney('999999999')).toBe('9999999.99');
    expect(MAX_AMOUNT_DIGITS).toBe(9);
    // Classic float traps stay exact.
    expect(toCents(digitsToMoney('10'))).toBe(10);
    expect(toCents('0.29') + toCents('0.01')).toBe(30);
    expect(formatBRL(digitsToMoney('999999999'), 'pt-BR')).toBe('R$\u00a09.999.999,99');
    expect(formatBRL('0.10', 'en-US')).toBe('R$0.10');
  });

  it.each([
    ['1.234,56', '123456'],
    ['1234.56', '123456'],
    ['R$ 1.234,56', '123456'],
    ['1,234.56', '123456'],
    ['1.234', '123400'], // a thousands group, not cents
    ['1.234.567', '123456700'],
    ['0,05', '5'],
    ['00012,30', '1230'],
    ['12.5', '1250'],
    ['R$ 50', '5000'],
    ['-50,00', '5000'],
  ])('a pasted %p reads as %p cents', (pasted, cents) => {
    expect(parsePastedAmount(pasted)).toBe(cents);
  });

  it.each([['abc'], [''], ['R$'], ['.,']])('garbage %p is no amount', (pasted) => {
    expect(parsePastedAmount(pasted)).toBeNull();
  });

  it('the pad stops at the maximum; delete and leading zeros behave', async () => {
    const onChange = jest.fn();
    const capture = { change: jest.fn(), complete: jest.fn() } as never;
    await render(
      <I18nProvider>
        <AmountInput digits="999999999" onChange={onChange} capture={capture} />
      </I18nProvider>,
    );
    await fireEvent.press(screen.getByTestId('amount-key-1'));
    expect(onChange).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('amount-key-del'));
    expect(onChange).toHaveBeenLastCalledWith('99999999');
    expect(normalizeDigits('0000')).toBe('');
  });

  test.failing('m1: a paste above the maximum is refused, not silently truncated', () => {
    // "R$ 12.345.678,90" becomes R$ 1.234.567,89 today (the last digits are cut).
    const cents = parsePastedAmount('R$ 12.345.678,90');
    expect(cents === null || cents === '1234567890').toBe(true);
  });

  test.failing('m2: a paste into an amount already typed replaces it', async () => {
    const onChange = jest.fn();
    const capture = { change: jest.fn(), complete: jest.fn() } as never;
    await render(
      <I18nProvider>
        <AmountInput digits="500" onChange={onChange} capture={capture} />
      </I18nProvider>,
    );
    const shown = formatBRL('5.00', 'pt-BR');
    // The OS pastes at the caret (end of "R$ 5,00"): today the digits merge to R$ 5.001.234,56.
    await fireEvent.changeText(screen.getByTestId('amount-field'), `${shown}1.234,56`);
    expect(onChange).toHaveBeenLastCalledWith('123456');
  });
});

// --- (2) idempotency ----------------------------------------------------------------------

function flowWith(replies: (ActionResult | { status: number; body: unknown })[]) {
  const session = new SessionManager();
  session.start({
    token: 'tok',
    idle_timeout_seconds: 600,
    handle: 'marina',
    first_name: 'Marina',
    password_set: true,
  });
  const keys: string[] = [];
  const bodies: string[] = [];
  const impl = (async (_url: RequestInfo | URL, init?: RequestInit) => {
    keys.push((init?.headers as Record<string, string>)['Idempotency-Key'] ?? '');
    bodies.push(String(init?.body));
    await new Promise((r) => setTimeout(r, 5));
    const next = replies.shift() ?? { status: 200, body: { status: 'completed', operation: OP } };
    const reply =
      'body' in next && 'status' in next && typeof next.status === 'number'
        ? next
        : { status: 200, body: next };
    return new Response(JSON.stringify(reply.body), { status: reply.status as number });
  }) as typeof fetch;
  const client = new BankClient({
    baseUrl: 'http://bank.test',
    session,
    fetchImpl: impl,
    maxAttempts: 1,
    sleep: async () => undefined,
  });
  const build = jest.fn(async () => ({
    schema_version: 'app-signals-v1' as const,
    source: 'device' as const,
    collected_at: '2026-12-23T12:00:00.000Z',
  }));
  const flow = new PixFlow({ client, uuid: uuidSequence(), signals: { build } });
  flow.choose('+5511987654321', RECIPIENT);
  flow.setAmount('150.00');
  return { flow, keys, bodies };
}

describe('QA 5.7 Pix idempotency', () => {
  test.failing(
    'M1: two confirms of the same draft before the first answer send one Idempotency-Key',
    async () => {
      // pix.md PIX-12: the key is made when the review opens; PixFlow makes it on confirm,
      // after an await, so a re-entrant confirm builds a second action. Live: two Pix booked.
      const { flow, keys } = flowWith([]);
      await Promise.all([flow.confirm(), flow.confirm()]);
      expect(new Set(keys).size).toBe(1);
    },
  );

  it('422 INVALID_APP_SIGNALS: one resend without signals under a new key, never a third', async () => {
    const refused = { status: 422, body: { error: 'INVALID_APP_SIGNALS', message: 'm' } };
    const { flow, keys, bodies } = flowWith([refused, refused]);
    const out = await flow.confirm();
    expect(out.kind).toBe('error');
    expect(keys).toHaveLength(2);
    expect(keys[0]).not.toBe(keys[1]);
    expect(bodies[0]).toContain('app_signals');
    expect(bodies[1]).not.toContain('app_signals');
    expect(flow.awaitingAnswer).toBe(false);
  });

  it('no answer, then 422 INVALID_APP_SIGNALS on the same key: resent once without signals', async () => {
    const { flow, keys, bodies } = flowWith([
      { status: 502, body: { error: 'BAD_GATEWAY' } },
      { status: 422, body: { error: 'INVALID_APP_SIGNALS', message: 'm' } },
    ]);
    expect((await flow.confirm()).kind).toBe('unconfirmed');
    expect((await flow.confirm()).kind).toBe('sent');
    expect(keys[0]).toBe(keys[1]);
    expect(bodies[0]).toBe(bodies[1]);
    expect(keys[2]).not.toBe(keys[1]);
    // Safe only if the bank's 422 proves the first key booked nothing: see bank
    // tests/unit/test_qa57.py (M2) for the case where it does not.
  });

  it('an unknown status or why is never shown as sent', () => {
    expect(pixOutcome({ status: 'weird' as never }).kind).toBe('error');
    expect(pixOutcome({ status: 'completed' } as ActionResult).kind).toBe('error');
    const denied = pixOutcome({ status: 'denied', why_category: 'brand_new' as never });
    expect(denied).toMatchObject({ kind: 'denied', variant: 'a' });
    expect(finalOutcome({ ...OP, status: 'in_review' })).toBeNull();
    expect(finalOutcome({ ...OP, status: 'denied', result: 'expired' })).toMatchObject({
      variant: 'd',
    });
  });
});

// --- (3) held polling ---------------------------------------------------------------------

describe('QA 5.7 held polling', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('reads at 5, 15, 35, 65, 95 s', async () => {
    const at: number[] = [];
    const t0 = Date.now();
    const poller = new HeldPoller({
      read: async () => {
        at.push(Math.round((Date.now() - t0) / 1000));
        return { ...OP, status: 'in_review' };
      },
      onRead: () => undefined,
    });
    const done = poller.run();
    for (let i = 0; i < 100; i += 1) {
      await act(async () => {
        await jest.advanceTimersByTimeAsync(1000);
      });
    }
    expect(at).toEqual([5, 15, 35, 65, 95]);
    poller.stop();
    expect(await done).toBe('stopped');
    expect(jest.getTimerCount()).toBe(0);
  });

  it('stop() during a read drops its answer; no timer is left behind', async () => {
    let resolveRead: ((op: Operation) => void) | null = null;
    const onRead = jest.fn();
    const poller = new HeldPoller({
      read: () => new Promise<Operation>((resolve) => (resolveRead = resolve)),
      onRead,
    });
    const done = poller.run();
    await act(async () => {
      await jest.advanceTimersByTimeAsync(5000);
    });
    expect(resolveRead).not.toBeNull();
    poller.stop();
    resolveRead!({ ...OP, status: 'completed', result: 'released' });
    expect(await done).toBe('stopped');
    expect(onRead).not.toHaveBeenCalled();
    expect(jest.getTimerCount()).toBe(0);
  });

  it('the 24 h total counts a released hold once and a denied hold not at all', () => {
    const now = Date.UTC(2026, 11, 23, 15);
    const at = '2026-12-23T14:00:00Z';
    const s: Statement = {
      balance_brl: '1900.00',
      operations: [],
      lines: [
        { kind: 'pix_hold', amount_brl: '-3100.00', created_at: at, operation_id: 'a' },
        { kind: 'pix_hold_release', amount_brl: '3100.00', created_at: at, operation_id: 'a' },
        { kind: 'pix_out', amount_brl: '-3100.00', created_at: at, operation_id: 'a' },
        { kind: 'pix_hold', amount_brl: '-200.00', created_at: at, operation_id: 'b' },
        { kind: 'pix_hold_release', amount_brl: '200.00', created_at: at, operation_id: 'b' },
      ],
    };
    expect(pixOutLast24hCents(s, now)).toBe(310000);
  });
});

// --- (6) tabs: Android back, the demo panel from Você --------------------------------------

const SESSION = {
  token: 'tok',
  idle_timeout_seconds: 600,
  handle: 'marina',
  first_name: 'Marina',
  password_set: true,
};
const ME = {
  handle: 'marina',
  name: 'Marina Duarte',
  first_name: 'Marina',
  account_number: '0001-000123-4',
  balance_brl: '9200.50',
};
const DEMO = {
  demo: true,
  scenarios: ['travel'],
  directives: true,
  directives_note: 'note',
  otp_code: '123456',
  customers: [],
  face_captures: {},
};

function bankWith(demo: boolean) {
  return fakeBank({
    'GET /v1/demo': demo ? { status: 200, body: DEMO } : { status: 404, body: { error: 'X' } },
    'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
    'GET /v1/me': { status: 200, body: ME },
    'GET /v1/me/statement': {
      status: 200,
      body: { balance_brl: '9200.50', lines: [], operations: [] },
    },
    'GET /v1/security/devices': {
      status: 200,
      body: { max_trusted: 2, trusted: [], previous: [] },
    },
    'GET /v1/security/pix-limits': {
      status: 200,
      body: {
        day: { per_pix_brl: '5000.00', per_day_brl: '20000.00' },
        night: { per_pix_brl: '1000.00', per_day_brl: '1000.00' },
      },
    },
    'POST /v1/pix/keys/lookup': { status: 200, body: RECIPIENT },
    'POST /v1/pix': { status: 200, body: { status: 'completed', operation: OP } },
  });
}

async function start(bank: ReturnType<typeof fakeBank>) {
  const store = new MemoryStore();
  await seedOnboarded(store);
  await loadOrCreateCredential(store, nodeCrypto);
  await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
  await render(
    <Root
      deps={() => ({
        baseUrl: 'http://bank.test',
        store,
        crypto: nodeCrypto,
        fetchImpl: bank.impl,
        clock: () => Date.UTC(2026, 11, 23, 15),
      })}
    />,
  );
  for (const d of '2468') await fireEvent.press(await screen.findByRole('button', { name: d }));
  expect(await screen.findByTestId('home')).toBeTruthy();
}

describe('QA 5.7 tabs and the review', () => {
  afterEach(() => jest.restoreAllMocks());

  it('Android back on another tab goes to Início first', async () => {
    jest.replaceProperty(Platform, 'OS', 'android');
    const handlers: (() => boolean)[] = [];
    jest.spyOn(BackHandler, 'addEventListener').mockImplementation((_e, h) => {
      handlers.push(h as () => boolean);
      return { remove: () => handlers.splice(handlers.indexOf(h as () => boolean), 1) };
    });
    await start(bankWith(false));
    await fireEvent.press(screen.getByTestId('tab-security'));
    expect(await screen.findByTestId('security-hub')).toBeTruthy();
    const handled = await act(async () => handlers.at(-1)?.());
    expect(handled).toBe(true);
    expect(screen.getByTestId('tab-home')).toBeSelected();
  });

  it('Você: 7 taps on the version line open the demo panel (demo mode only)', async () => {
    await start(bankWith(true));
    await fireEvent.press(screen.getByTestId('tab-you'));
    const version = await screen.findByTestId('version-taps');
    for (let i = 0; i < 7; i += 1) await fireEvent.press(version);
    expect(await screen.findByTestId('demo-panel')).toBeTruthy();
  });

  // M1 in the UI: two presses delivered in one JS batch (a busy JS thread) both run onConfirm
  // with the stale busy = false closure, and PixFlow makes a key per confirm.
  test.failing('M1: a double press on "Enviar Pix" sends one Pix', async () => {
    const bank = bankWith(false);
    await start(bank);
    await fireEvent.press(await screen.findByTestId('action-pix'));
    await fireEvent.changeText(await screen.findByTestId('pix-key-input'), '(11) 98765-4321');
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Sim, continuar' }));
    await screen.findByTestId('pix-amount');
    for (const d of '15000') await fireEvent.press(screen.getByTestId(`amount-key-${d}`));
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    const confirm = await screen.findByTestId('pix-confirm');
    await act(async () => {
      fireEvent.press(confirm);
      fireEvent.press(confirm);
    });
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    expect(bank.keys('POST /v1/pix')).toHaveLength(1);
  });
});
