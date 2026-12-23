/**
 * Step 5.6 end to end through the real navigator, a fake bank and simulated sensors that hand
 * the app RAW readings (a precise coordinate, an SSID), as the OS does.
 */
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import * as Clipboard from 'expo-clipboard';
import { AccessibilityInfo, Alert, Linking } from 'react-native';

import { SCENARIO_KEY } from '../demo/scenarios';
import { loadOrCreateCredential, saveAccount, STORE_KEYS } from '../device/credential';
import { Root } from '../Root';
import { navigationRef } from './RootNavigator';
import { validateAppSignals } from '../signals/schema';
import { SIGNAL_KEYS } from '../signals/settings';
import { fakeBank } from '../test/bank';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';
import { fakeSensors, RAW_FIX, RAW_SSID } from '../test/sensors';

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
  face_captures: { 'capture-demo-ok': 'passes', 'capture-demo-bureau-ok': 'bureau' },
};
const CUSTOMERS = [{ handle: 'marina', first_name: 'Marina', masked_cpf: '•••.456.789-••' }];
const ME = { balance_brl: '12500.00', first_name: 'Marina' };
const ALLOWED = {
  '': [
    'schema_version',
    'source',
    'scenario',
    'collected_at',
    'typing',
    'touch',
    'geo',
    'network',
    'device',
  ],
  typing: ['field', 'sample_size', 'interval_mean_ms', 'interval_stdev_ms', 'pasted'],
  touch: ['tap_count', 'interval_mean_ms', 'interval_stdev_ms'],
  geo: ['geohash', 'permission'],
  network: ['kind', 'wifi_hash'],
  device: ['platform', 'os_major', 'physical', 'rooted', 'app_version'],
} as Record<string, string[]>;

function bankWith(demo: boolean, extra: Record<string, unknown> = {}) {
  return fakeBank({
    'GET /v1/demo': demo
      ? { status: 200, body: DEMO }
      : { status: 404, body: { error: 'NOT_FOUND' } },
    'GET /v1/customers': { status: 200, body: CUSTOMERS },
    'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
    'GET /v1/me': { status: 200, body: ME },
    'POST /v1/sessions/logout': { status: 204 },
    ...(extra as Record<string, { status: number; body?: unknown }>),
  });
}

async function start(
  bank: ReturnType<typeof fakeBank>,
  {
    store = new MemoryStore(),
    sensors = fakeSensors(),
    onboarded = true,
    remembered = false,
  }: {
    store?: MemoryStore;
    sensors?: ReturnType<typeof fakeSensors>;
    onboarded?: boolean;
    remembered?: boolean;
  } = {},
) {
  if (onboarded) await seedOnboarded(store);
  if (remembered) {
    await loadOrCreateCredential(store, nodeCrypto);
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
  }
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

afterEach(() => jest.restoreAllMocks());

describe('consent and permissions (ONB-02, ONB-11, ONB-12)', () => {
  it('a fresh install: privacy first, then login, then the explainers, then Home', async () => {
    const bank = bankWith(false);
    const sensors = fakeSensors({ permission: { status: 'undetermined', canAskAgain: true } });
    const { store } = await start(bank, { onboarded: false, sensors });

    expect(
      await screen.findByRole('header', { name: 'Antes de começar: o que lemos do seu celular' }),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('checkbox'));
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(await store.get(SIGNAL_KEYS.consent)).toBe('1');

    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    await fireEvent.press(await screen.findByRole('button', { name: /^Marina, CPF/ }));
    await tapPin('2468');
    // Location was never asked: the first login says so, and nothing was read.
    const [login] = bank.bodies('POST /v1/sessions');
    expect(login.app_signals.geo).toEqual({ geohash: null, permission: 'unavailable' });
    expect(sensors.calls.fix).toBe(0);

    expect(
      await screen.findByRole('header', { name: 'Reconhecer seus lugares de sempre' }),
    ).toBeTruthy();
    expect(sensors.calls.request).toBe(0); // our explainer comes before the OS dialog
    await fireEvent.press(screen.getByRole('button', { name: 'Permitir localização' }));
    expect(await screen.findByText('Pronto. Localização ativada.')).toBeTruthy();
    expect(sensors.calls.request).toBe(1);
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));

    expect(
      await screen.findByRole('header', { name: 'Seu jeito de digitar também protege você' }),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(await screen.findByText('R$\u00A012.500,00')).toBeTruthy();
    expect(await store.get(SIGNAL_KEYS.explainedLocation)).toBe('1');
    expect(await store.get(SIGNAL_KEYS.explainedRhythm)).toBe('1');
  });

  it('saying no keeps the app working, and the next login sends denied and no rhythm', async () => {
    const bank = bankWith(false);
    const sensors = fakeSensors({
      permission: { status: 'undetermined', canAskAgain: true },
      requestAnswer: { status: 'denied', canAskAgain: false },
    });
    const store = new MemoryStore();
    await store.set(SIGNAL_KEYS.consent, '1');
    await start(bank, { store, onboarded: false, sensors, remembered: true });

    await tapPin('2468');
    await fireEvent.press(await screen.findByRole('button', { name: 'Permitir localização' }));
    expect(
      await screen.findByText(
        'Tudo bem. Talvez peçamos mais confirmações. Você pode ativar depois em Segurança.',
      ),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent(
      await screen.findByRole('switch', { name: 'Usar meu ritmo para me proteger' }),
      'valueChange',
      false,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();

    // Sign out and in again: geo denied, typing and touch null; the login still goes through.
    jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, buttons) => buttons?.[1]?.onPress?.());
    await fireEvent.press(await screen.findByTestId('tab-you'));
    await fireEvent.press(screen.getByRole('button', { name: 'Sair' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    await fireEvent.press(await screen.findByRole('button', { name: /^Marina, CPF/ }));
    await tapPin('2468');
    expect(await screen.findByTestId('home')).toBeTruthy();
    const last = bank.bodies('POST /v1/sessions').at(-1);
    expect(last.app_signals.geo).toEqual({ geohash: null, permission: 'denied' });
    expect(last.app_signals.typing).toBeNull();
    expect(last.app_signals.touch).toBeNull();
    expect(await store.get(SIGNAL_KEYS.rhythm)).toBe('0');
    // On Android the SSID needs location: without it, no hash (the fake still gives one,
    // so only the switch and the OS decide).
    expect(last.app_signals.network.kind).toBe('wifi');
  });

  it('"Agora não" skips the location dialog', async () => {
    const bank = bankWith(false);
    const sensors = fakeSensors({ permission: { status: 'undetermined', canAskAgain: true } });
    const store = new MemoryStore();
    await store.set(SIGNAL_KEYS.consent, '1');
    await store.set(SIGNAL_KEYS.explainedRhythm, '1');
    await start(bank, { store, onboarded: false, sensors, remembered: true });
    await tapPin('2468');
    await fireEvent.press(await screen.findByRole('button', { name: 'Agora não' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
    expect(sensors.calls.request).toBe(0);
  });
});

describe('privacy: nothing raw ever reaches the bank', () => {
  it('login and binding carry only derived, allowlisted values', async () => {
    const log = jest.spyOn(console, 'log').mockImplementation(() => undefined);
    const warn = jest.spyOn(console, 'warn');
    const error = jest.spyOn(console, 'error');
    const bank = bankWith(false, {
      'POST /v1/sessions': { status: 409, body: { error: 'INSTALL_NOT_BOUND', message: 'm' } },
      'POST /v1/bindings': { status: 200, body: { status: 'completed', session: SESSION } },
    });
    await start(bank);
    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    await fireEvent.press(await screen.findByRole('button', { name: /^Marina, CPF/ }));
    await tapPin('2468');
    await fireEvent.press(await screen.findByRole('button', { name: 'Continuar' }));
    expect(await screen.findByText('Pronto. Este celular agora é de confiança.')).toBeTruthy();

    const raw = [
      String(RAW_FIX.latitude),
      String(RAW_FIX.longitude),
      '-23.5616',
      '-46.6559',
      RAW_SSID,
      'Casa-Marina',
    ];
    for (const call of bank.calls) {
      for (const value of raw) expect(call.body ?? '').not.toContain(value);
      expect(call.url).not.toMatch(/-23\.56|-46\.65|Casa/);
    }
    for (const key of ['POST /v1/sessions', 'POST /v1/bindings']) {
      const [body] = bank.bodies(key);
      const signals = body.app_signals;
      expect(() => validateAppSignals(signals, Date.now())).not.toThrow();
      for (const [section, value] of Object.entries(signals)) {
        expect(ALLOWED['']).toContain(section);
        if (value && typeof value === 'object') {
          for (const inner of Object.keys(value)) expect(ALLOWED[section]).toContain(inner);
        }
      }
      expect(signals.geo).toEqual({ geohash: '6gycf', permission: 'granted' });
      expect(signals.network.wifi_hash).toMatch(/^[0-9a-f]{16}$/);
      expect(signals.typing).toMatchObject({ field: 'password', sample_size: 3, pasted: false });
      // The password is in the body (it is the login), but never inside app_signals.
      expect(JSON.stringify(signals)).not.toContain('2468');
      expect(signals.source).toBe('device');
    }
    for (const spy of [log, warn, error]) {
      for (const args of spy.mock.calls) {
        const text = args.map(String).join(' ');
        for (const value of raw) expect(text).not.toContain(value);
      }
    }
  });
});

describe('demo panel (DEMO-01)', () => {
  it('outside demo mode: no hidden gesture, no banner, a stored scenario is never sent', async () => {
    const store = new MemoryStore();
    await store.set(SCENARIO_KEY, JSON.stringify({ id: 'travel', cell: 'manaus' }));
    const bank = bankWith(false);
    await start(bank, { store, remembered: true });
    expect(await screen.findByTestId('password')).toBeTruthy();
    expect(screen.queryByTestId('demo-trigger')).toBeNull();
    expect(screen.queryByTestId('demo-banner')).toBeNull();
    await tapPin('2468');
    expect(await screen.findByTestId('home')).toBeTruthy();
    await fireEvent.press(await screen.findByTestId('tab-you'));
    expect(screen.queryByTestId('version-taps')).toBeNull();
    expect(screen.getByText(/^Versão \d/)).toBeTruthy();
    const [login] = bank.bodies('POST /v1/sessions');
    expect(login.app_signals.source).toBe('device');
    expect(login.app_signals.geo.geohash).toBe('6gycf');
  });

  it('the build flag off hides it even in demo mode', async () => {
    const bank = bankWith(true);
    const store = new MemoryStore();
    await seedOnboarded(store);
    const deps = () => ({
      baseUrl: 'http://bank.test',
      store,
      crypto: nodeCrypto,
      fetchImpl: bank.impl,
      demoPanel: false,
    });
    await render(<Root deps={deps} />);
    expect(await screen.findByTestId('welcome')).toBeTruthy();
    expect(screen.queryByTestId('demo-trigger')).toBeNull();
  });

  it('travel: set before login, a DEMO banner everywhere, the event tagged; then off', async () => {
    const bank = bankWith(true, {
      'GET /v1/demo/events': {
        status: 200,
        body: [
          {
            event_id: '6a1f0000-0000-5000-8000-000000000001',
            occurred_at: '2026-12-23T14:20:11Z',
            use_case: 'login',
            outcome: 'step_up',
            amount_brl: null,
            why_category: 'new_place',
            review_deadline: null,
            scenario: 'travel',
          },
          {
            event_id: '6a1f0000-0000-5000-8000-000000000002',
            occurred_at: '2026-12-23T14:22:05Z',
            use_case: 'pix',
            outcome: 'manual_review',
            amount_brl: '3500.00',
            why_category: 'new_account',
            review_deadline: '2026-12-23T14:52:05Z',
            scenario: 'new_wifi',
          },
        ],
      },
    });
    const announce = jest.spyOn(AccessibilityInfo, 'announceForAccessibility');
    await start(bank, { remembered: true });
    await fireEvent(await screen.findByTestId('demo-trigger'), 'longPress');
    expect(await screen.findByTestId('demo-panel')).toBeTruthy();
    expect(screen.getByText('nenhum cenário ativo')).toBeTruthy();
    // Not signed in yet: the log is empty and the burst cannot run.
    expect(screen.getByText('nenhum evento ainda')).toBeTruthy();

    await fireEvent.press(screen.getByTestId('scenario-travel'));
    expect(await screen.findByText('cenário ativo: travel → Recife')).toBeTruthy();
    expect(announce).toHaveBeenCalledWith(
      'Modo demonstração ligado: travel. Toque para abrir o painel.',
    );
    await fireEvent.press(screen.getByRole('button', { name: 'célula: Recife' }));
    expect(await screen.findByText('cenário ativo: travel → Porto Alegre')).toBeTruthy();
    expect(screen.getByTestId('demo-banner')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));

    expect(await screen.findByTestId('password')).toBeTruthy();
    expect(screen.getByText('DEMO · travel')).toBeTruthy();
    await tapPin('2468');
    expect(await screen.findByTestId('home')).toBeTruthy();
    expect(screen.getByText('DEMO · travel')).toBeTruthy();
    const [login] = bank.bodies('POST /v1/sessions');
    expect(login.app_signals).toMatchObject({
      source: 'scenario',
      scenario: 'travel',
      geo: { geohash: '6fet4', permission: 'granted' },
    });
    expect(() => validateAppSignals(login.app_signals, Date.now())).not.toThrow();

    // The panel from the banner: the log links to the dashboard, never a reason code.
    const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(undefined);
    await fireEvent.press(screen.getByTestId('demo-banner'));
    expect(await screen.findByText('cliente: Marina (marina)')).toBeTruthy();
    expect(await screen.findByText(/14:22:05\s+pix\s+R\$\s3\.500,00\s+manual_review/)).toBeTruthy();
    // new_wifi and pix_burst rows, and the new_wifi log line.
    expect(screen.getAllByText('efeito no shadow')).toHaveLength(3);
    await fireEvent.press(screen.getAllByRole('button', { name: 'abrir no dashboard' })[0]!);
    expect(open).toHaveBeenCalledWith(
      'http://dash.test/decisions/6a1f0000-0000-5000-8000-000000000001',
    );
    await fireEvent.press(screen.getAllByRole('button', { name: 'Copiar' })[0]!);
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith(
      expect.stringContaining('login · step_up'),
    );

    await fireEvent.press(screen.getByRole('button', { name: 'Desligar' }));
    expect(await screen.findByText('nenhum cenário ativo')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
    expect(screen.queryByTestId('demo-banner')).toBeNull();
  });

  it('SEC-40 shows what the last login sent; the version opens the panel', async () => {
    const bank = bankWith(true);
    await start(bank, { remembered: true });
    await tapPin('2468');
    // SEC-40 lives in the Security tab now (5.7).
    await fireEvent.press(await screen.findByTestId('tab-security'));
    await fireEvent.press(await screen.findByTestId('open-signals'));
    expect(await screen.findByRole('header', { name: 'O que lemos do seu celular' })).toBeTruthy();
    await fireEvent.press(
      screen.getByRole('button', { name: 'Ver o que foi enviado no último acesso' }),
    );
    expect(screen.getByText('Área: 6gycf (cerca de 5 km)')).toBeTruthy();
    expect(screen.getByText(/^Senha: 3 mudanças, ritmo médio \d+ ms$/)).toBeTruthy();
    expect(screen.getByText('Origem: celular')).toBeTruthy();
    await fireEvent(screen.getByTestId('switch-geo'), 'valueChange', false);
    expect(screen.getByTestId('switch-geo').props.value).toBe(false);
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));

    await fireEvent.press(await screen.findByTestId('tab-you'));
    const version = await screen.findByTestId('version-taps');
    for (let i = 0; i < 7; i++) await fireEvent.press(version);
    expect(await screen.findByTestId('demo-panel')).toBeTruthy();
  });

  it('pix_burst sends real Pix to the synthetic key, tagged, and can stop', async () => {
    const bank = bankWith(true, {
      'POST /v1/pix': { status: 200, body: { status: 'in_review' } },
      'GET /v1/demo/events': { status: 200, body: [] },
    });
    await start(bank, { remembered: true });
    await tapPin('2468');
    await fireEvent.press(await screen.findByTestId('tab-you'));
    await fireEvent.press(await screen.findByTestId('version-taps'));
    for (let i = 0; i < 6; i++) await fireEvent.press(screen.getByTestId('version-taps'));
    await fireEvent.press(await screen.findByTestId('scenario-pix_burst'));
    expect(await screen.findByText(/cenário ativo: pix_burst → 5 x R\$\s700,00/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Rodar' }));
    expect(await screen.findByText('1/5 enviados')).toBeTruthy();
    const [pix] = bank.bodies('POST /v1/pix');
    expect(pix).toMatchObject({
      key: '6d0c5c3e-0b1a-4c5e-9f00-0000000b0057',
      amount_brl: '700.00',
      app_signals: { source: 'scenario', scenario: 'pix_burst' },
    });
    expect(pix.app_signals.typing).toBeNull();
    expect(bank.keys('POST /v1/pix')[0]).toMatch(/^[0-9a-f-]{36}$/);
    await fireEvent.press(screen.getByRole('button', { name: 'Parar' }));
    expect(screen.getByRole('button', { name: 'Rodar' })).toBeTruthy();
  });

  it('switching to another scenario stops a running burst', async () => {
    const bank = bankWith(true, {
      'POST /v1/pix': { status: 200, body: { status: 'completed' } },
      'GET /v1/demo/events': { status: 200, body: [] },
    });
    await start(bank, { remembered: true });
    await tapPin('2468');
    await fireEvent.press(await screen.findByTestId('tab-you'));
    for (let i = 0; i < 7; i++) await fireEvent.press(await screen.findByTestId('version-taps'));
    await fireEvent.press(await screen.findByTestId('scenario-pix_burst'));
    await fireEvent.press(screen.getByRole('button', { name: 'Rodar' }));
    expect(await screen.findByText('1/5 enviados')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('scenario-sim_swap'));
    expect(await screen.findByText('cenário ativo: sim_swap')).toBeTruthy();
    expect(screen.queryByText(/enviados/)).toBeNull();
    // The stopped burst ends its wait at once and sends nothing more.
    await act(async () => new Promise((r) => setTimeout(r, 20)));
    expect(bank.bodies('POST /v1/pix')).toHaveLength(1);
  });

  it('taps on the panel are dropped however it closes (swipe down, Android back)', async () => {
    const bank = bankWith(true);
    await start(bank, { remembered: true });
    await fireEvent(await screen.findByTestId('demo-trigger'), 'longPress');
    expect(await screen.findByTestId('demo-panel')).toBeTruthy();
    for (let i = 0; i < 3; i++)
      await fireEvent(screen.getByTestId('touch-capture'), 'touchStart', {});
    await act(async () => navigationRef.goBack());
    expect(await screen.findByTestId('password')).toBeTruthy();
    await tapPin('2468');
    expect(await screen.findByTestId('home')).toBeTruthy();
    expect(bank.bodies('POST /v1/sessions')[0].app_signals.touch).toBeNull();
  });

  it('new_device: a fresh install id after a confirmation, back to the picker', async () => {
    const bank = bankWith(true);
    const { store } = await start(bank, { remembered: true });
    const before = await store.get(STORE_KEYS.installId);
    await fireEvent(await screen.findByTestId('demo-trigger'), 'accessibilityAction', {
      nativeEvent: { actionName: 'openDemo' },
    });
    const alert = jest.spyOn(Alert, 'alert');
    alert.mockImplementationOnce(() => undefined); // cancel: nothing happens
    await fireEvent.press(await screen.findByTestId('scenario-new_device'));
    expect(screen.getByText('nenhum cenário ativo')).toBeTruthy();
    alert.mockImplementationOnce((_t, _m, buttons) => buttons?.[1]?.onPress?.());
    await fireEvent.press(screen.getByTestId('scenario-new_device'));
    expect(await screen.findByRole('header', { name: 'Entrar num celular novo' })).toBeTruthy();
    const after = await store.get(STORE_KEYS.installId);
    expect(after).toMatch(/^[0-9a-f-]{36}$/);
    expect(after).not.toBe(before);
    expect(await store.get(STORE_KEYS.account)).toBeNull();
    expect(screen.getByText('DEMO · new_device')).toBeTruthy();
  });

  it('switch customer signs out and goes to the picker', async () => {
    const bank = bankWith(true);
    const { store } = await start(bank, { remembered: true });
    await tapPin('2468');
    await act(async () => undefined);
    await fireEvent.press(await screen.findByTestId('tab-you'));
    await fireEvent.press(await screen.findByTestId('version-taps'));
    for (let i = 0; i < 6; i++) await fireEvent.press(screen.getByTestId('version-taps'));
    await fireEvent.press(await screen.findByRole('button', { name: 'Trocar cliente' }));
    expect(await screen.findByRole('header', { name: 'Entrar num celular novo' })).toBeTruthy();
    expect(bank.calls.some((c) => c.url.endsWith('/v1/sessions/logout'))).toBe(true);
    expect(await store.get(STORE_KEYS.account)).toBeNull();
  });

  it('reset wipes local data after RESET and starts over at the privacy screen', async () => {
    const bank = bankWith(true);
    const { store } = await start(bank);
    await fireEvent(await screen.findByTestId('demo-trigger'), 'longPress');
    await fireEvent.press(await screen.findByTestId('scenario-sim_swap'));
    await fireEvent.press(screen.getByRole('button', { name: 'Resetar app' }));
    await fireEvent.changeText(screen.getByTestId('reset-word'), 'RESET');
    await fireEvent.press(screen.getByTestId('reset-confirm'));
    expect(
      await screen.findByRole('header', { name: 'Antes de começar: o que lemos do seu celular' }),
    ).toBeTruthy();
    expect(await store.get(SCENARIO_KEY)).toBeNull();
    expect(await store.get(SIGNAL_KEYS.consent)).toBeNull();
    expect(screen.queryByTestId('demo-banner')).toBeNull();
  });
});
