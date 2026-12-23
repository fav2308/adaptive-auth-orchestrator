/**
 * QA 5.5: edge cases of the login flow. `test.failing` marks a confirmed bug (strict: it
 * turns red once the bug is fixed, so the marker must then be removed).
 */
import { fireEvent, render, screen } from '@testing-library/react-native';

import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import type { Challenge } from '../api/types';
import { loadOrCreateCredential, saveAccount as save } from '../device/credential';
import type { SecureStorePort } from '../device/ports';
import { AuthFlow } from '../flow/authFlow';
import { Root } from '../Root';
import { noSignals } from '../signals/appSignals';
import { fakeBank } from '../test/bank';
import { MemoryStore, nodeCrypto, uuidSequence } from '../test/fakes';

jest.mock('expo-font', () => ({ useFonts: () => [true, null] }));

const SESSION = {
  token: 'tok',
  idle_timeout_seconds: 600,
  handle: 'marina',
  first_name: 'Marina',
  password_set: true,
};
const PASSWORD_CHALLENGE: Challenge = {
  challenge_id: 'c1',
  factor: 'transactional_password',
  status: 'pending',
  dispatched: true,
  remaining_attempts: 3,
  expires_at: '2026-12-23T12:05:00Z',
  why_category: 'new_place',
};
const UNAVAILABLE = { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } };

async function saveAccount(store: SecureStorePort, account: { handle: string; firstName: string }) {
  await loadOrCreateCredential(store, nodeCrypto);
  await save(store, account);
}

async function start(bank: ReturnType<typeof fakeBank>, store: MemoryStore) {
  const deps = () => ({
    baseUrl: 'http://bank.test',
    store,
    crypto: nodeCrypto,
    fetchImpl: bank.impl,
  });
  await render(<Root deps={deps} />);
}

const tapPin = async (digits: string) => {
  for (const d of digits) await fireEvent.press(screen.getByRole('button', { name: d }));
};

async function flowWith(bank: ReturnType<typeof fakeBank>) {
  const store = new MemoryStore();
  const credential = await loadOrCreateCredential(store, nodeCrypto);
  const client = new BankClient({
    baseUrl: 'http://bank.test',
    session: new SessionManager(),
    fetchImpl: bank.impl,
    maxAttempts: 1,
  });
  return new AuthFlow({ client, credential, uuid: uuidSequence(), signals: noSignals });
}

describe('QA 5.5: 503 during a challenge', () => {
  test.failing(
    'a wrong answer replayed from the 503 screen still says "wrong" on the challenge',
    async () => {
      const bank = fakeBank({
        'GET /v1/demo': { status: 404 },
        'POST /v1/sessions': {
          status: 200,
          body: { status: 'challenge_required', flow_token: 'f', challenge: PASSWORD_CHALLENGE },
        },
      });
      let n = 0;
      bank.on('POST /v1/challenges/c1/attempts', () =>
        ++n === 1
          ? UNAVAILABLE
          : {
              status: 200,
              body: {
                status: 'challenge_required',
                challenge: { ...PASSWORD_CHALLENGE, remaining_attempts: 2 },
              },
            },
      );
      const store = new MemoryStore();
      await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
      await start(bank, store);
      await screen.findByRole('header', { name: 'Olá, Marina' });
      await tapPin('2468');
      await screen.findByTestId('challenge');
      await tapPin('1111');
      await screen.findByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' });
      await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
      expect(await screen.findByText('Senha incorreta. Você tem mais 2 tentativas.')).toBeTruthy();
      const keys = bank.keys('POST /v1/challenges/c1/attempts');
      expect(keys).toHaveLength(2);
      expect(keys[1]).toBe(keys[0]);
    },
  );

  test.failing('an error on the 503 retry is shown, not dropped', async () => {
    const bank = fakeBank({ 'GET /v1/demo': { status: 404 } });
    let n = 0;
    bank.on('POST /v1/sessions', () =>
      ++n === 1 ? UNAVAILABLE : { status: 423, body: { error: 'PASSWORD_LOCKED', message: 'm' } },
    );
    const store = new MemoryStore();
    await saveAccount(store, { handle: 'marina', firstName: 'Marina' });
    await start(bank, store);
    await screen.findByRole('header', { name: 'Olá, Marina' });
    await tapPin('2468');
    await screen.findByRole('header', { name: 'Não conseguimos confirmar seu acesso agora' });
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    await screen.findByTestId('password');
    // UnavailableRoute goes back on an error outcome and the copy is lost.
    expect(screen.getByTestId('password-error')).toBeTruthy();
  });
});

describe('QA 5.5: AuthFlow', () => {
  test.failing(
    'a login replay that keeps answering SESSION_EXPIRED is not retried forever',
    async () => {
      const bank = fakeBank({});
      bank.on('POST /v1/sessions', () =>
        bank.calls.length > 20
          ? { status: 500, body: { error: 'STOP', message: 'm' } }
          : { status: 401, body: { error: 'SESSION_EXPIRED', message: 'm' } },
      );
      const flow = await flowWith(bank);
      await flow.login('marina', '2468');
      // At most the first try and one re-login with a new key.
      expect(bank.keys('POST /v1/sessions').length).toBeLessThanOrEqual(2);
    },
  );

  test.failing('signing out forgets the last action (it holds the password)', async () => {
    const bank = fakeBank({
      'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
      'POST /v1/sessions/logout': { status: 204 },
    });
    const flow = await flowWith(bank);
    expect((await flow.login('marina', '2468')).kind).toBe('home');
    await flow.signOut();
    expect(flow.canRetry).toBe(false);
  });
});
