/**
 * QA 5.6: consent order, scenario tagging during a Pix burst and the signal contract at the
 * bank. Each `test.failing` is a confirmed bug or a spec deviation; it turns green (and must
 * become a plain `it`) once fixed.
 */
import { act, fireEvent, render, screen } from '@testing-library/react-native';

import { bootstrap } from '../flow/bootstrap';
import { Root } from '../Root';
import { fakeBank } from '../test/bank';
import { loadOrCreateCredential, saveAccount } from '../device/credential';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';
import { fakeSensors } from '../test/sensors';

jest.mock('expo-font', () => ({ useFonts: () => [true, null] }));

const SESSION = {
  token: 'tok',
  idle_timeout_seconds: 600,
  handle: 'marina',
  first_name: 'Marina',
  password_set: true,
};
const DEMO = {
  demo: true,
  scenarios: ['travel', 'new_wifi', 'sim_swap', 'pix_burst', 'new_device'],
  directives_note: 'note',
  otp_code: '123456',
  customers: [],
  face_captures: {},
};
const CUSTOMERS = [{ handle: 'marina', first_name: 'Marina', masked_cpf: '•••.456.789-••' }];

function bankWith(demo: boolean, extra: Record<string, { status: number; body?: unknown }> = {}) {
  return fakeBank({
    'GET /v1/demo': demo
      ? { status: 200, body: DEMO }
      : { status: 404, body: { error: 'NOT_FOUND' } },
    'GET /v1/customers': { status: 200, body: CUSTOMERS },
    'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
    'GET /v1/me': { status: 200, body: { balance_brl: '12500.00', first_name: 'Marina' } },
    'GET /v1/demo/events': { status: 200, body: [] },
    'POST /v1/sessions/logout': { status: 204 },
    ...extra,
  });
}

async function start(
  bank: ReturnType<typeof fakeBank>,
  opts: { onboarded: boolean; remembered?: boolean; sensors?: ReturnType<typeof fakeSensors> },
) {
  const store = new MemoryStore();
  if (opts.onboarded) await seedOnboarded(store);
  if (opts.remembered) {
    await loadOrCreateCredential(store, nodeCrypto);
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
  }
  const sensors = opts.sensors ?? fakeSensors();
  const deps = () => ({
    baseUrl: 'http://bank.test',
    store,
    crypto: nodeCrypto,
    fetchImpl: bank.impl,
    sensors: sensors.ports,
    dashboardUrl: 'http://dash.test',
  });
  await render(<Root deps={deps} />);
  return { store, sensors };
}

const tapPin = async (digits: string) => {
  for (const d of digits) await fireEvent.press(screen.getByRole('button', { name: d }));
};

/** From the privacy screen of a fresh install to the first login (LOG-11). */
async function firstLogin(touchesOnPrivacy = 0) {
  await screen.findByTestId('privacy');
  for (let i = 0; i < touchesOnPrivacy; i++) {
    // A touch start bubbles to TouchCapture, as a finger on the screen does.
    await fireEvent(screen.getByTestId('privacy-accept'), 'touchStart', {});
  }
  await fireEvent.press(screen.getByRole('checkbox'));
  await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
  await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
  await fireEvent.press(await screen.findByRole('button', { name: /^Marina, CPF/ }));
  await tapPin('2468');
  await screen.findByRole('header', { name: 'Reconhecer seus lugares de sempre' });
}

afterEach(() => jest.restoreAllMocks());

describe('QA 5.6 consent order', () => {
  test.failing(
    'touches before the ONB-02 consent are not measured (5.6 note: "before anything is read")',
    async () => {
      const bank = bankWith(false);
      await start(bank, { onboarded: false });
      await firstLogin(3);
      const [login] = bank.bodies('POST /v1/sessions');
      // Today: touch = {tap_count: 3, ...}, taken on ONB-02 before the box was ticked.
      expect(login.app_signals.touch).toBeNull();
    },
  );

  test.failing(
    'typing cadence is not sent before ONB-12 was shown (ONB-12 "explained here before use"; ADR q4)',
    async () => {
      const bank = bankWith(false);
      await start(bank, { onboarded: false });
      await firstLogin();
      const [login] = bank.bodies('POST /v1/sessions');
      // Today: typing = {field: password, sample_size: 3, ...} on the very first login, before the
      // person ever saw ONB-12 or its switch.
      expect(login.app_signals.typing).toBeNull();
    },
  );

  test.failing(
    'no location fix before ONB-11, even when the OS permission is already granted (5.6 note)',
    async () => {
      const bank = bankWith(false);
      // Expo Go shares one location permission across projects: it can already be granted.
      const sensors = fakeSensors({ permission: { status: 'granted', canAskAgain: true } });
      await start(bank, { onboarded: false, sensors });
      await firstLogin();
      const [login] = bank.bodies('POST /v1/sessions');
      expect(sensors.calls.fix).toBe(0);
      expect(login.app_signals.geo).toEqual({ geohash: null, permission: 'unavailable' });
    },
  );
});

describe('QA 5.6 pix_burst tagging', () => {
  test.failing(
    'turning the scenario off during a burst stops it: no Pix leaves untagged',
    async () => {
      // Hold the 20 s wait between Pix so the test decides when the next one goes.
      const real = global.setTimeout;
      let next: (() => void) | null = null;
      jest.spyOn(global, 'setTimeout').mockImplementation(((fn: () => void, ms?: number) => {
        if (ms === 20_000) {
          next = fn;
          return 0 as unknown as ReturnType<typeof setTimeout>;
        }
        return real(fn, ms);
      }) as typeof setTimeout);

      const bank = bankWith(true, {
        'POST /v1/pix': { status: 200, body: { status: 'completed' } },
      });
      await start(bank, { onboarded: true, remembered: true });
      await tapPin('2468');
      await screen.findByTestId('home');
      for (let i = 0; i < 7; i++) await fireEvent.press(await screen.findByTestId('version-taps'));
      await fireEvent.press(await screen.findByTestId('scenario-pix_burst'));
      await fireEvent.press(screen.getByRole('button', { name: 'Rodar' }));
      expect(await screen.findByText('1/5 enviados')).toBeTruthy();

      // The person turns the scenario off; the Stop button disappears with it.
      await fireEvent.press(screen.getByRole('button', { name: 'Desligar' }));
      expect(await screen.findByText('nenhum cenário ativo')).toBeTruthy();
      expect(screen.queryByRole('button', { name: 'Parar' })).toBeNull();

      await act(async () => {
        (next as (() => void) | null)?.();
        await new Promise((r) => real(r, 10));
      });
      const sources = bank.bodies('POST /v1/pix').map((b) => b.app_signals?.source);
      // Today: ['scenario', 'device']: a real burst Pix is sent as a normal customer event.
      expect(sources).toEqual(['scenario']);
    },
  );
});

describe('QA 5.6 signal contract at the bank', () => {
  test.failing(
    'a 422 INVALID_APP_SIGNALS (phone clock ahead) does not fail the login (ADR-0052 §5)',
    async () => {
      const replies = [
        { status: 404, body: { error: 'NOT_FOUND', message: 'm' } },
        { status: 422, body: { error: 'INVALID_APP_SIGNALS', message: 'm' } },
        { status: 200, body: { status: 'completed', session: SESSION } },
      ];
      const impl = (async () => {
        const r = replies.shift()!;
        return new Response(JSON.stringify(r.body), { status: r.status });
      }) as typeof fetch;
      const store = new MemoryStore();
      await seedOnboarded(store);
      const services = await bootstrap({
        baseUrl: 'http://bank.test',
        store,
        crypto: nodeCrypto,
        fetchImpl: impl,
        sensors: fakeSensors().ports,
        // The phone clock runs 60 s ahead: the client check (its own clock) passes it.
        clock: () => Date.now() + 60_000,
      });
      const out = await services.flow.login('marina', '2468');
      expect(out.kind).toBe('home');
    },
  );
});
