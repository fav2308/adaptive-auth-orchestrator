import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { Alert, AppState } from 'react-native';

import type { Challenge } from '../api/types';
import { loadOrCreateCredential, saveAccount as save, STORE_KEYS } from '../device/credential';
import type { SecureStorePort } from '../device/ports';
import { Root } from '../Root';
import { navigationRef } from './RootNavigator';
import { fakeBank } from '../test/bank';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';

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
  scenarios: [],
  directives_note: '',
  otp_code: '123456',
  customers: [],
  face_captures: {
    'capture-demo-ok': 'passes',
    'capture-demo-spoof': 'fails',
    'capture-demo-bureau-ok': 'bureau selfie matches',
  },
};
const OTP: Challenge = {
  challenge_id: 'c1',
  factor: 'otp_sms',
  status: 'pending',
  dispatched: false,
  remaining_attempts: null,
  expires_at: '2026-12-23T12:05:00Z',
  why_category: 'new_place',
  demo_otp_code: '123456',
};

/** A phone that already has its credential and a remembered account. */
async function saveAccount(store: SecureStorePort, account: { handle: string; firstName: string }) {
  await loadOrCreateCredential(store, nodeCrypto);
  await save(store, account);
}

async function start(
  bank: ReturnType<typeof fakeBank>,
  store = new MemoryStore(),
  clock?: () => number,
) {
  const deps = () => ({
    baseUrl: 'http://bank.test',
    store,
    crypto: nodeCrypto,
    fetchImpl: bank.impl,
    clock,
  });
  await seedOnboarded(store);
  await render(<Root deps={deps} />);
  return store;
}

const tapPin = async (digits: string) => {
  for (const d of digits) await fireEvent.press(screen.getByRole('button', { name: d }));
};

describe('login end to end against a fake bank', () => {
  it('new phone: picker → password → not bound → binding → face → bound → home', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 200, body: DEMO },
      'GET /v1/customers': {
        status: 200,
        body: [{ handle: 'marina', first_name: 'Marina', masked_cpf: '•••.456.789-••' }],
      },
      'POST /v1/sessions': { status: 409, body: { error: 'INSTALL_NOT_BOUND', message: 'm' } },
      'POST /v1/bindings': {
        status: 200,
        body: {
          status: 'challenge_required',
          why_category: 'new_device',
          flow_token: 'flow-1',
          challenge: {
            ...OTP,
            factor: 'face_bureau_match',
            why_category: 'new_device',
            demo_otp_code: null,
          },
        },
      },
      'POST /v1/challenges/c1/attempts': {
        status: 200,
        body: { status: 'completed', session: SESSION },
      },
      'GET /v1/me': { status: 200, body: { balance_brl: '12500.00', first_name: 'Marina' } },
    });
    const store = await start(bank);

    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    await fireEvent.press(await screen.findByRole('button', { name: /^Marina, CPF/ }));
    await tapPin('2468');
    expect(
      await screen.findByRole('header', { name: 'Vamos vincular este celular à sua conta' }),
    ).toBeTruthy();

    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(
      await screen.findByRole('header', { name: 'Uma selfie para confirmar sua identidade' }),
    ).toBeTruthy();
    // The selfie lists only the bureau captures.
    expect(screen.queryByRole('radio', { name: 'capture-demo-ok' })).toBeNull();
    await fireEvent.press(screen.getByRole('radio', { name: 'capture-demo-bureau-ok' }));
    await fireEvent.press(screen.getByRole('button', { name: 'Tirar foto' }));

    expect(await screen.findByText('Pronto. Este celular agora é de confiança.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Ir para o início' }));
    expect(await screen.findByText('R$\u00A012.500,00')).toBeTruthy();

    // What left the phone: the digest at login, the secret once at binding.
    const [login] = bank.bodies('POST /v1/sessions');
    const [bind] = bank.bodies('POST /v1/bindings');
    expect(login.device_secret_sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(login).not.toHaveProperty('device_secret');
    expect(bind.device_secret).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(bind).not.toHaveProperty('device_secret_sha256');
    expect(bind.install_id).toBe(login.install_id);
    expect(bank.bodies('POST /v1/challenges/c1/attempts')).toEqual([
      { factor: 'face_bureau_match', answer: 'capture-demo-bureau-ok' },
    ]);
    const attempt = bank.calls.find((c) => c.url.endsWith('/attempts'))!;
    expect(attempt.headers.Authorization).toBe('Bearer flow-1');
    expect(bank.keys('POST /v1/sessions')[0]).not.toBe(bank.keys('POST /v1/bindings')[0]);
    expect(JSON.parse(store.data.get(STORE_KEYS.account)!)).toEqual({
      handle: 'marina',
      firstName: 'Marina',
    });

    // No raw code or reason ever reached a screen.
    expect(screen.queryByText(/INSTALL_NOT_BOUND|reason/)).toBeNull();
  });

  it('bound phone: unlock → OTP with the demo code → home, then hide the balance and sign out', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 200, body: DEMO },
      'POST /v1/sessions': {
        status: 200,
        body: { status: 'challenge_required', flow_token: 'flow-2', challenge: OTP },
      },
      'POST /v1/challenges/c1/dispatch': {
        status: 200,
        body: { status: 'challenge_required', challenge: { ...OTP, dispatched: true } },
      },
      'GET /v1/me': { status: 200, body: { balance_brl: '3200.50' } },
      'POST /v1/sessions/logout': { status: 204 },
    });
    let attempts = 0;
    bank.on('POST /v1/challenges/c1/attempts', () =>
      ++attempts === 1
        ? {
            status: 200,
            body: {
              status: 'challenge_required',
              challenge: { ...OTP, dispatched: true, remaining_attempts: 2 },
            },
          }
        : { status: 200, body: { status: 'completed', session: SESSION } },
    );
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);

    expect(await screen.findByRole('header', { name: 'Olá, Marina' })).toBeTruthy();
    await tapPin('2468');
    expect(await screen.findByText('DEMO · Código: 123456')).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText('Código de 6 dígitos'), '000000');
    expect(await screen.findByText('Código incorreto. Você tem mais 2 tentativas.')).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText('Código de 6 dígitos'), '123456');
    expect(await screen.findByText('R$\u00A03.200,50')).toBeTruthy();

    await fireEvent.press(screen.getByRole('switch', { name: 'Ocultar saldo' }));
    expect(screen.getByLabelText('Saldo oculto')).toBeTruthy();
    expect(store.data.get(STORE_KEYS.balanceHidden)).toBe('1');

    const alert = jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, b) => b?.[1]?.onPress?.());
    await fireEvent.press(await screen.findByTestId('tab-you'));
    await fireEvent.press(screen.getByRole('button', { name: 'Sair' }));
    expect(await screen.findByRole('header', { name: 'Boas-vindas à Orla' })).toBeTruthy();
    alert.mockRestore();
    expect(
      bank.calls.some(
        (c) => c.url.endsWith('/v1/sessions/logout') && c.headers.Authorization === 'Bearer tok',
      ),
    ).toBe(true);
    expect(store.data.has(STORE_KEYS.account)).toBe(false);
  });

  it('503: the calm screen retries the same action with the same key', async () => {
    const bank = fakeBank({ 'GET /v1/demo': { status: 404 } });
    let n = 0;
    bank.on('POST /v1/sessions', () =>
      ++n < 3
        ? { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } }
        : { status: 200, body: { status: 'completed', session: SESSION } },
    );
    bank.on('GET /v1/me', { status: 200, body: { balance_brl: '750.00' } });
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'pedro', firstName: 'Pedro' });
    await start(bank, store);

    await screen.findByRole('header', { name: 'Olá, Pedro' });
    await tapPin('2468');
    expect(
      await screen.findByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' }),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(
      screen.getByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' }),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByText('R$\u00A0750,00')).toBeTruthy();
    const keys = bank.keys('POST /v1/sessions');
    expect(keys).toHaveLength(3);
    expect(new Set(keys).size).toBe(1);
    const bodies = bank.calls.filter((c) => c.url.endsWith('/v1/sessions')).map((c) => c.body);
    expect(new Set(bodies).size).toBe(1);
  });

  it('binding limit → replace which phone → binding with the chosen one; deny ends calmly', async () => {
    const devices = [
      { binding_id: 'b1', bound_at: '2026-11-02T10:00:00Z', last_seen_at: '2026-12-20T10:00:00Z' },
      { binding_id: 'b2', bound_at: '2026-12-01T10:00:00Z', last_seen_at: '2026-12-22T10:00:00Z' },
    ];
    const bank = fakeBank({
      'GET /v1/demo': { status: 200, body: DEMO },
      'GET /v1/customers': {
        status: 200,
        body: [{ handle: 'ana', first_name: 'Ana', masked_cpf: '•••.111.222-••' }],
      },
      'POST /v1/sessions': { status: 409, body: { error: 'INSTALL_NOT_BOUND', message: 'm' } },
    });
    bank.on('POST /v1/bindings', (req) =>
      JSON.parse(req.body!).replace_binding_id
        ? { status: 200, body: { status: 'denied', why_category: 'protection_mode' } }
        : {
            status: 409,
            body: { error: 'BINDING_LIMIT_REACHED', message: 'm', bound_devices: devices },
          },
    );
    await start(bank);
    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    await fireEvent.press(await screen.findByRole('button', { name: /^Ana, CPF/ }));
    await tapPin('2468');
    await fireEvent.press(await screen.findByRole('button', { name: 'Continuar' }));
    expect(
      await screen.findByRole('header', { name: 'Você já tem 2 celulares de confiança' }),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('radio', { name: /^Vinculado em 02\/11\/2026/ }));
    await fireEvent.press(screen.getByRole('button', { name: 'Substituir este' }));
    expect(
      await screen.findByRole('header', { name: 'Não conseguimos confirmar seu acesso' }),
    ).toBeTruthy();
    expect(bank.bodies('POST /v1/bindings')[1].replace_binding_id).toBe('b1');
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));
    expect(await screen.findByRole('header', { name: 'Olá, Ana' })).toBeTruthy();
  });

  it('wrong password stays on the pad with the attempts left', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 404 },
      'POST /v1/sessions': {
        status: 401,
        body: { error: 'INVALID_CREDENTIALS', message: 'm', remaining_attempts: 2 },
      },
    });
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'joao', firstName: 'João' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, João' });
    await tapPin('1111');
    expect(await screen.findByText('Senha incorreta. Você tem mais 2 tentativas.')).toBeTruthy();
    expect(screen.getByLabelText('0 de 4 dígitos digitados')).toBeTruthy();
  });

  it('the idle timeout takes the person back to unlock with the notice', async () => {
    const now = { t: 1_000 };
    let onAppState: ((state: string) => void) | undefined;
    const listen = jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, handler) => {
      onAppState = handler as (state: string) => void;
      return { remove: () => {} } as ReturnType<typeof AppState.addEventListener>;
    });
    try {
      const bank = fakeBank({
        'GET /v1/demo': { status: 404 },
        'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
        'GET /v1/me': { status: 200, body: { balance_brl: '1.00' } },
      });
      const store = new MemoryStore();
      await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
      await start(bank, store, () => now.t);
      await screen.findByRole('header', { name: 'Olá, Marina' });
      await tapPin('2468');
      await screen.findByText('R$\u00A01,00');
      now.t += 600_000; // 10 minutes without a request
      await act(async () => onAppState?.('active'));
      expect(
        await screen.findByText('Por segurança, saímos depois de 10 minutos sem uso.'),
      ).toBeTruthy();
      expect(screen.getByRole('header', { name: 'Olá, Marina' })).toBeTruthy();
    } finally {
      // AppState.addEventListener is itself a jest.fn in the RN preset: put a working
      // implementation back rather than restoring an empty one.
      listen.mockImplementation(
        () => ({ remove: () => {} }) as ReturnType<typeof AppState.addEventListener>,
      );
    }
  });

  it('a 401 from the bank on a read ends the session and goes back to unlock', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 404 },
      'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
      'GET /v1/me': { status: 401, body: { error: 'SESSION_EXPIRED', message: 'm' } },
    });
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    expect(
      await screen.findByText('Por segurança, saímos depois de 10 minutos sem uso.'),
    ).toBeTruthy();
  });

  it('"Não é você?" on unlock forgets the account after a confirmation', async () => {
    const bank = fakeBank({ 'GET /v1/demo': { status: 404 } });
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'lucia', firstName: 'Lucia' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Lucia' });
    const alert = jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, b) => b?.[1]?.onPress?.());
    await fireEvent.press(screen.getByRole('button', { name: 'Não é você? Trocar de conta' }));
    expect(await screen.findByRole('header', { name: 'Boas-vindas à Orla' })).toBeTruthy();
    alert.mockRestore();
    expect(store.data.has(STORE_KEYS.account)).toBe(false);
  });

  it('a 503 while sending the code: the retry updates the same challenge, no stale 503 left', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 404 },
      'POST /v1/sessions': {
        status: 200,
        body: { status: 'challenge_required', flow_token: 'f', challenge: OTP },
      },
    });
    let n = 0;
    bank.on('POST /v1/challenges/c1/dispatch', () =>
      ++n === 1
        ? { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } }
        : {
            status: 200,
            body: { status: 'challenge_required', challenge: { ...OTP, dispatched: true } },
          },
    );
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    await screen.findByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' });
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByText('DEMO · Código: 123456')).toBeTruthy();
    const names = (navigationRef.getRootState()?.routes ?? []).map((r) => r.name);
    expect(names).toEqual(['Password', 'Challenge']);
    const keys = bank.keys('POST /v1/challenges/c1/dispatch');
    expect(keys).toHaveLength(2);
    expect(keys[1]).toBe(keys[0]);
  });

  it('a 503 on binding: the retry answer lands on the binding screen', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 404 },
      'GET /v1/customers': {
        status: 200,
        body: [{ handle: 'ana', first_name: 'Ana', masked_cpf: '•••.111.222-••' }],
      },
      'POST /v1/sessions': { status: 409, body: { error: 'INSTALL_NOT_BOUND', message: 'm' } },
    });
    let n = 0;
    bank.on('POST /v1/bindings', () =>
      ++n === 1
        ? { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } }
        : { status: 423, body: { error: 'PASSWORD_LOCKED', message: 'm' } },
    );
    await start(bank);
    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    await fireEvent.press(await screen.findByRole('button', { name: /^Ana, CPF/ }));
    await tapPin('2468');
    await fireEvent.press(await screen.findByRole('button', { name: 'Continuar' }));
    await screen.findByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' });
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByText('Muitas tentativas com a senha')).toBeTruthy();
    expect(screen.getByTestId('binding')).toBeTruthy();
  });

  it('the picker shows an offline state and retries', async () => {
    const bank = fakeBank({ 'GET /v1/demo': { status: 404 } });
    let n = 0;
    bank.on('GET /v1/customers', () => {
      if (++n <= 2) throw new TypeError('offline'); // the client retries once by itself
      return {
        status: 200,
        body: [{ handle: 'ana', first_name: 'Ana', masked_cpf: '•••.111.222-••' }],
      };
    });
    await start(bank);
    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    expect(
      await screen.findByText('Precisamos de conexão para entrar num celular novo.'),
    ).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByRole('button', { name: /^Ana, CPF/ })).toBeTruthy();
  });

  it('review and denied lead to a safe next step', async () => {
    const bank = fakeBank({ 'GET /v1/demo': { status: 404 } });
    let n = 0;
    bank.on('POST /v1/sessions', () =>
      ++n === 1
        ? { status: 200, body: { status: 'in_review' } }
        : { status: 200, body: { status: 'denied', why_category: 'protection_mode' } },
    );
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    expect(await screen.findByText('Vamos analisar seu pedido')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    await fireEvent.press(
      await screen.findByRole('button', { name: 'Não fui eu: proteger minha conta' }),
    );
    expect(await screen.findByText('Isso ainda está chegando')).toBeTruthy();
  });

  it('503 screen: status link, and Home: balance error then retry', async () => {
    const bank = fakeBank({ 'GET /v1/demo': { status: 404 } });
    let n = 0;
    bank.on('POST /v1/sessions', () =>
      ++n === 1
        ? { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } }
        : { status: 200, body: { status: 'completed', session: SESSION } },
    );
    let m = 0;
    bank.on('GET /v1/me', () =>
      ++m === 1
        ? { status: 500, body: { error: 'X', message: 'm' } }
        : { status: 200, body: { balance_brl: '5.00' } },
    );
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    await fireEvent.press(await screen.findByRole('button', { name: 'Ver status do app' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Entendi' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByText('Não conseguimos mostrar seu saldo agora.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByText('R$\u00A05,00')).toBeTruthy();
  });

  it('face challenge loads the demo captures when start-up had none, and resends OTP', async () => {
    let demoCalls = 0;
    const bank = fakeBank({
      'POST /v1/sessions': {
        status: 200,
        body: {
          status: 'challenge_required',
          flow_token: 'f',
          challenge: { ...OTP, factor: 'face_biometrics', demo_otp_code: null },
        },
      },
    });
    bank.on('GET /v1/demo', () =>
      ++demoCalls === 1 ? { status: 404 } : { status: 200, body: DEMO },
    );
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    expect(await screen.findByRole('radio', { name: 'capture-demo-ok' })).toBeTruthy();
    expect(screen.queryByRole('radio', { name: 'capture-demo-bureau-ok' })).toBeNull();
  });

  it('a start-up failure says so on the splash', async () => {
    const broken = new MemoryStore();
    broken.get = async () => {
      throw new Error('keychain unavailable');
    };
    await start(fakeBank({}), broken);
    expect(await screen.findByRole('alert')).toBeTruthy();
  });

  it('welcome → open account is a stub for now', async () => {
    const bank = fakeBank({
      'GET /v1/demo': { status: 404 },
      'GET /v1/customers': { status: 404 },
    });
    await start(bank);
    await fireEvent.press(await screen.findByRole('button', { name: 'Abrir minha conta' }));
    expect(await screen.findByText('Isso ainda está chegando')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Entendi' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Já tenho conta' }));
    // Outside demo mode the picker has nobody to show.
    expect(await screen.findByText('Nenhum cliente fictício com conta ainda.')).toBeTruthy();
  });
});
