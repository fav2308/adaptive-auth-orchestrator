/**
 * Pix end to end through the app (pix.md) against a fake bank: every ActionResult outcome,
 * one Idempotency-Key per confirm, the held-Pix polling, and the balance after a Pix.
 */
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import * as Clipboard from 'expo-clipboard';
import { Alert, BackHandler, Platform, Share } from 'react-native';

import type { Challenge, Operation, Recipient, Statement } from '../api/types';
import { loadOrCreateCredential, saveAccount } from '../device/credential';
import { Root } from '../Root';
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
const ME = {
  handle: 'marina',
  name: 'Marina Duarte',
  first_name: 'Marina',
  account_number: '0001-000123-4',
  balance_brl: '9200.50',
};
const RECIPIENT: Recipient = {
  key_type: 'phone',
  masked_key: '+5511•••••4321',
  name: 'João S.',
  masked_document: '***.123.456-**',
  bank: 'Banco Exemplo 001',
};
// 12:00 in Brasília: the day period.
const NOW = Date.UTC(2026, 11, 23, 15);
const OP: Operation = {
  operation_id: 'op-1',
  kind: 'pix',
  status: 'completed',
  amount_brl: '150.00',
  created_at: '2026-12-23T15:00:00Z',
  review_deadline: null,
  result: null,
  details: {
    recipient_name: 'João S.',
    recipient_key_type: 'phone',
    recipient_masked_key: '+5511•••••4321',
    recipient_bank: 'Banco Exemplo 001',
  },
};
const HELD: Operation = {
  ...OP,
  operation_id: 'op-held',
  status: 'in_review',
  amount_brl: '3500.00',
  review_deadline: '2026-12-23T15:30:00Z',
};
const OTP: Challenge = {
  challenge_id: 'c9',
  factor: 'otp_sms',
  status: 'pending',
  dispatched: false,
  remaining_attempts: null,
  expires_at: '2026-12-23T15:05:00Z',
  why_category: 'high_value',
  demo_otp_code: '123456',
};
const EMPTY: Statement = { balance_brl: '9200.50', lines: [], operations: [] };

function bankWith(extra: Record<string, { status: number; body?: unknown }> = {}) {
  return fakeBank({
    'GET /v1/demo': { status: 404, body: { error: 'NOT_FOUND', message: 'm' } },
    'POST /v1/sessions': { status: 200, body: { status: 'completed', session: SESSION } },
    'GET /v1/me': { status: 200, body: ME },
    'GET /v1/me/statement': { status: 200, body: EMPTY },
    'GET /v1/security/devices': {
      status: 200,
      body: { max_trusted: 2, trusted: [], previous: [] },
    },
    'GET /v1/security/logins': { status: 200, body: [] },
    'GET /v1/security/pix-limits': {
      status: 200,
      body: {
        day: { per_pix_brl: '5000.00', per_day_brl: '20000.00' },
        night: { per_pix_brl: '5000.00', per_day_brl: '20000.00' },
      },
    },
    'POST /v1/pix/keys/lookup': { status: 200, body: RECIPIENT },
    'POST /v1/sessions/logout': { status: 204 },
    ...extra,
  });
}

async function start(bank: ReturnType<typeof fakeBank>, clock: () => number = () => NOW) {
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
        clock,
      })}
    />,
  );
  for (const d of '2468') await fireEvent.press(await screen.findByRole('button', { name: d }));
  expect(await screen.findByTestId('home')).toBeTruthy();
  return store;
}

/** Home → key → recipient → amount → review. */
async function toReview(cents: string) {
  await fireEvent.press(await screen.findByTestId('action-pix'));
  await fireEvent.changeText(await screen.findByTestId('pix-key-input'), '(11) 98765-4321');
  await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
  expect(await screen.findByText('Primeiro Pix para esta pessoa')).toBeTruthy();
  await fireEvent.press(screen.getByRole('button', { name: 'Sim, continuar' }));
  await screen.findByTestId('pix-amount');
  for (const d of cents) await fireEvent.press(screen.getByTestId(`amount-key-${d}`));
  await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
  return screen.findByTestId('pix-review');
}

describe('Pix end to end', () => {
  afterEach(() => jest.restoreAllMocks());

  it('allow: review → sent → receipt; the balance and activity refresh on Home', async () => {
    const bank = bankWith({
      'POST /v1/pix': { status: 200, body: { status: 'completed', operation: OP } },
    });
    await start(bank);
    expect(await screen.findByTestId('activity-empty')).toBeTruthy();
    await toReview('15000');
    expect(screen.getByLabelText('Enviar R$\u00A0150,00 para João S.')).toBeTruthy();
    expect(bank.bodies('POST /v1/pix/keys/lookup')).toEqual([{ key: '+5511987654321' }]);

    // After the Pix the bank's balance and statement change; Home reads them again.
    bank.on('GET /v1/me', { status: 200, body: { ...ME, balance_brl: '9050.50' } });
    bank.on('GET /v1/me/statement', {
      status: 200,
      body: {
        balance_brl: '9050.50',
        lines: [
          {
            kind: 'pix_out',
            amount_brl: '-150.00',
            created_at: OP.created_at,
            operation_id: 'op-1',
          },
        ],
        operations: [OP],
      },
    });
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    expect(screen.getByLabelText('Valor: R$\u00A0150,00')).toBeTruthy();

    const [body] = bank.bodies('POST /v1/pix');
    expect(body).toMatchObject({ key: '+5511987654321', amount_brl: '150.00' });
    expect(body.app_signals.typing.field).toBe('pix_amount');
    expect(body.app_signals.typing.sample_size).toBeGreaterThan(0);
    // Derived only: no digits typed, no key, no coordinates in the signals.
    expect(JSON.stringify(body.app_signals)).not.toMatch(/15000|98765|latitude/);
    expect(bank.keys('POST /v1/pix')[0]).toMatch(/^[0-9a-f-]{36}$/);

    await fireEvent.press(screen.getByRole('button', { name: 'Ver comprovante' }));
    expect(await screen.findByTestId('receipt-watermark')).toBeTruthy();
    expect(screen.getByText('Comprovante simulado. Não vale como pagamento real.')).toBeTruthy();
    const share = jest
      .spyOn(Share, 'share')
      .mockResolvedValue({ action: 'sharedAction', activityType: undefined });
    await fireEvent.press(screen.getByRole('button', { name: 'Compartilhar' }));
    expect(share.mock.calls[0]![0].message).toMatch(/^SIMULADO[\s\S]*\nSIMULADO/);
    await fireEvent.press(screen.getByRole('button', { name: 'Copiar' }));
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith('op-1');
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Voltar ao início' }));

    expect(await screen.findByText('R$\u00A09.050,50')).toBeTruthy();
    expect(await screen.findByTestId('row-op-1')).toBeTruthy();
    expect(
      screen.getByLabelText(/^Saída de R\$\s150,00, Pix para João S\., \d\d:\d\d$/),
    ).toBeTruthy();

    // The recipient is now a recent contact in the Pix tab.
    await fireEvent.press(screen.getByTestId('tab-pix'));
    await fireEvent.press(await screen.findByRole('button', { name: 'João S.' }));
    expect(await screen.findByTestId('pix-recipient')).toBeTruthy();
    expect(screen.queryByText('Primeiro Pix para esta pessoa')).toBeNull();
  });

  it('no answer: "Tentar de novo" resends the same Idempotency-Key and body', async () => {
    let n = 0;
    const bank = bankWith();
    bank.on('POST /v1/pix', () =>
      ++n < 2
        ? { status: 502, body: { error: 'BAD_GATEWAY', message: 'm' } }
        : { status: 200, body: { status: 'completed', operation: OP } },
    );
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(
      await screen.findByText('Ainda estamos confirmando. Seu Pix não será enviado duas vezes.'),
    ).toBeTruthy();
    expect(screen.getByTestId('pix-confirm')).toHaveTextContent('Tentar de novo');
    // The draft is locked while its send has no answer.
    expect(screen.getByRole('button', { name: 'Alterar' })).toBeDisabled();
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    const keys = bank.keys('POST /v1/pix');
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    const bodies = bank.bodies('POST /v1/pix');
    expect(bodies[0]).toEqual(bodies[1]);
  });

  it('step-up: OTP with the masked phone, a wrong code, then sent', async () => {
    const bank = bankWith({
      'POST /v1/pix': { status: 200, body: { status: 'challenge_required', challenge: OTP } },
      'POST /v1/challenges/c9/dispatch': {
        status: 200,
        body: {
          status: 'challenge_required',
          challenge: { ...OTP, dispatched: true, masked_phone: '(11) •••••-0001' },
        },
      },
    });
    let attempts = 0;
    bank.on('POST /v1/challenges/c9/attempts', () =>
      ++attempts === 1
        ? {
            status: 200,
            body: {
              status: 'challenge_required',
              challenge: { ...OTP, dispatched: true, remaining_attempts: 2 },
            },
          }
        : { status: 200, body: { status: 'completed', operation: OP } },
    );
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByText('Confirme que é você para enviar')).toBeTruthy();
    expect(screen.getByTestId('challenge-context')).toHaveTextContent(/150,00 · João S\./);
    expect(await screen.findByText('Por SMS para (11) •••••-0001')).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText('Código de 6 dígitos'), '000000');
    expect(await screen.findByText('Código incorreto. Você tem mais 2 tentativas.')).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText('Código de 6 dígitos'), '123456');
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    // The relay is with the session: no flow token.
    expect(bank.bodies('POST /v1/challenges/c9/attempts').at(-1)).toEqual({
      factor: 'otp_sms',
      answer: '123456',
    });
  });

  it('cancelling a step-up returns to the review; nothing is sent', async () => {
    const bank = bankWith({
      'POST /v1/pix': {
        status: 200,
        body: { status: 'challenge_required', challenge: { ...OTP, dispatched: true } },
      },
    });
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    await screen.findByText('Confirme que é você para enviar');
    jest.spyOn(Alert, 'alert').mockImplementation((_t, m, b) => {
      expect(m).toBe('O Pix não será enviado.');
      b?.[1]?.onPress?.();
    });
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('pix-review')).toBeTruthy();
  });

  it.each([
    ['high_value', undefined, 'pix-denied-a', 'Não conseguimos enviar este Pix'],
    ['protection_mode', undefined, 'pix-denied-b', 'Não conseguimos enviar agora'],
  ])('denied (%s) shows PIX-24 and that the money is safe', async (why, _x, testID, title) => {
    const bank = bankWith({
      'POST /v1/pix': {
        status: 200,
        body: { status: 'denied', why_category: why, operation: { ...OP, status: 'denied' } },
      },
    });
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId(testID)).toBeTruthy();
    expect(screen.getByRole('header', { name: title })).toBeTruthy();
    expect(screen.getByText('Seu dinheiro continua na sua conta.')).toBeTruthy();
    expect(screen.queryByText(/fraude/i)).toBeNull();
    if (testID === 'pix-denied-a') {
      expect(screen.getByRole('button', { name: 'Não fui eu: proteger minha conta' })).toBeTruthy();
      await fireEvent.press(screen.getByRole('button', { name: 'Voltar ao início' }));
      expect(await screen.findByTestId('home')).toBeTruthy();
    } else {
      // "Tentar de novo" is a new decision for the same draft.
      await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
      expect(await screen.findByTestId('pix-review')).toBeTruthy();
    }
  });

  it('a limit refusal stays on the review with "Ajustar limite"', async () => {
    const bank = bankWith({
      'POST /v1/pix': {
        status: 422,
        body: { error: 'PIX_LIMIT_EXCEEDED', message: 'm' },
      },
    });
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByText('Acima do seu limite de Pix durante o dia.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Ajustar limite' }));
    expect(await screen.findByTestId('sec-limits-screen')).toBeTruthy();
  });

  it('held: deadline, reserved amount, polling until released', async () => {
    jest.useFakeTimers({ doNotFake: ['nextTick', 'setImmediate'] });
    let clock = NOW;
    let reads = 0;
    const bank = bankWith({
      'POST /v1/pix': {
        status: 200,
        body: { status: 'in_review', why_category: 'new_account', operation: HELD },
      },
    });
    bank.on('GET /v1/pix/op-held', () =>
      ++reads < 2
        ? { status: 200, body: HELD }
        : { status: 200, body: { ...HELD, status: 'completed', result: 'released' } },
    );
    try {
      await start(bank, () => clock);
      await toReview('350000');
      await fireEvent.press(screen.getByTestId('pix-confirm'));
      expect(await screen.findByTestId('pix-held')).toBeTruthy();
      expect(screen.getByTestId('held-deadline')).toHaveTextContent(/^Resposta até \d\d:30$/);
      expect(screen.getByTestId('held-remaining')).toHaveTextContent('Faltam 30 min');
      expect(
        screen.getByLabelText('R$\u00A03.500,00 para João S. · reservado do seu saldo'),
      ).toBeTruthy();
      clock += 5 * 60_000;
      await act(async () => {
        await jest.advanceTimersByTimeAsync(5_000);
      });
      expect(reads).toBe(1);
      await act(async () => {
        await jest.advanceTimersByTimeAsync(10_000);
      });
      expect(reads).toBe(2);
      expect(await screen.findByTestId('pix-sent')).toBeTruthy();
      expect(screen.getByTestId('released-note')).toBeTruthy();
      await act(async () => {
        await jest.advanceTimersByTimeAsync(120_000);
      });
      expect(reads).toBe(2);
    } finally {
      jest.useRealTimers();
    }
  });

  it('held, then the bank no longer finds it (404): an unknown state, not "em análise"', async () => {
    jest.useFakeTimers({ doNotFake: ['nextTick', 'setImmediate'] });
    const bank = bankWith({
      'POST /v1/pix': { status: 200, body: { status: 'in_review', operation: HELD } },
      'GET /v1/pix/op-held': { status: 404, body: { error: 'OPERATION_NOT_FOUND', message: 'm' } },
    });
    try {
      await start(bank);
      await toReview('350000');
      await fireEvent.press(screen.getByTestId('pix-confirm'));
      await screen.findByTestId('pix-held');
      await act(async () => {
        await jest.advanceTimersByTimeAsync(5_000);
      });
      expect(await screen.findByTestId('pix-held-unknown')).toBeTruthy();
      expect(screen.queryByText('Seu Pix está em análise')).toBeNull();
      expect(screen.getByText('Algo não saiu como esperado')).toBeTruthy();
    } finally {
      jest.useRealTimers();
    }
  });

  it('held then expired: PIX-24 D', async () => {
    jest.useFakeTimers({ doNotFake: ['nextTick', 'setImmediate'] });
    const bank = bankWith({
      'POST /v1/pix': { status: 200, body: { status: 'in_review', operation: HELD } },
      'GET /v1/pix/op-held': {
        status: 200,
        body: { ...HELD, status: 'denied', result: 'expired' },
      },
    });
    try {
      await start(bank);
      await toReview('350000');
      await fireEvent.press(screen.getByTestId('pix-confirm'));
      await screen.findByTestId('pix-held');
      await act(async () => {
        await jest.advanceTimersByTimeAsync(5_000);
      });
      expect(await screen.findByTestId('pix-denied-d')).toBeTruthy();
      expect(screen.getByText('O tempo da análise acabou')).toBeTruthy();
    } finally {
      jest.useRealTimers();
    }
  });

  it('a held Pix shows on Home and opens the held screen; the statement filters it', async () => {
    const statement: Statement = {
      balance_brl: '0.00',
      lines: [
        {
          kind: 'pix_hold',
          amount_brl: '-3500.00',
          created_at: HELD.created_at,
          operation_id: 'op-held',
        },
      ],
      operations: [HELD, { ...OP, created_at: '2026-12-22T15:00:00Z' }],
    };
    const bank = bankWith({
      'GET /v1/me/statement': { status: 200, body: statement },
      'GET /v1/pix/op-held': { status: 200, body: HELD },
    });
    await start(bank);
    expect(await screen.findByTestId('held-card')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('open-statement'));
    expect(await screen.findByTestId('statement')).toBeTruthy();
    expect(screen.getByTestId('row-op-1')).toBeTruthy();
    await fireEvent.press(screen.getByRole('radio', { name: 'Entradas' }));
    expect(screen.getByText('Nada por aqui com este filtro.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('radio', { name: 'Em análise' }));
    await fireEvent.press(screen.getByTestId('row-op-held'));
    expect(await screen.findByTestId('pix-held')).toBeTruthy();
  });

  it('a key that does not exist, and a malformed one', async () => {
    const bank = bankWith({
      'POST /v1/pix/keys/lookup': { status: 422, body: { error: 'INVALID_PIX_KEY', message: 'm' } },
    });
    await start(bank);
    await fireEvent.press(await screen.findByTestId('action-pix'));
    await fireEvent.changeText(await screen.findByTestId('pix-key-input'), '529.982.247-24');
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(screen.getByText('Confira a chave: um CPF tem 11 números.')).toBeTruthy();
    (Clipboard.getStringAsync as jest.Mock).mockResolvedValueOnce('ana@exemplo.test');
    await fireEvent.press(screen.getByRole('button', { name: 'Colar' }));
    expect(await screen.findByDisplayValue('ana@exemplo.test')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(
      await screen.findByText('Não encontramos essa chave. Confira e tente de novo.'),
    ).toBeTruthy();
  });
});

describe('Pix routes: the less common paths', () => {
  afterEach(() => jest.restoreAllMocks());

  it('503 at the relay shows a retry that resends the same answer, then sent', async () => {
    const bank = bankWith({
      'POST /v1/pix': {
        status: 200,
        body: { status: 'challenge_required', challenge: { ...OTP, dispatched: true } },
      },
    });
    let n = 0;
    bank.on('POST /v1/challenges/c9/attempts', () =>
      ++n === 1
        ? { status: 503, body: { error: 'ORCHESTRATOR_UNAVAILABLE', message: 'm' } }
        : { status: 200, body: { status: 'completed', operation: OP } },
    );
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    await screen.findByText('Confirme que é você para enviar');
    await fireEvent.changeText(screen.getByLabelText('Código de 6 dígitos'), '123456');
    const retry = await screen.findByRole('button', { name: 'Tentar de novo' });
    await fireEvent.press(retry);
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    const keys = bank.keys('POST /v1/challenges/c9/attempts');
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);

    // "Fazer outro Pix" starts a new flow over Home.
    await fireEvent.press(screen.getByRole('button', { name: 'Fazer outro Pix' }));
    expect(await screen.findByTestId('pix-key')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
  });

  it('back paths: not this person, edit the amount, close the review', async () => {
    const bank = bankWith();
    await start(bank);
    await fireEvent.press(await screen.findByTestId('action-pix'));
    await fireEvent.changeText(await screen.findByTestId('pix-key-input'), 'ana@exemplo.test');
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Não é essa pessoa' }));
    expect(await screen.findByTestId('pix-key')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Sim, continuar' }));
    await fireEvent.press(await screen.findByTestId('amount-key-5'));
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Alterar' }));
    expect(await screen.findByLabelText('Valor: R$\u00A00,05')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
  });

  it('a lookup that fails is an error, not "not found"; CNPJ is never looked up', async () => {
    const bank = bankWith({
      'POST /v1/pix/keys/lookup': { status: 500, body: { error: 'INTERNAL', message: 'm' } },
    });
    await start(bank);
    await fireEvent.press(await screen.findByTestId('action-pix'));
    await fireEvent.changeText(await screen.findByTestId('pix-key-input'), '12345678000195');
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(await screen.findByText(/Não encontramos essa chave/)).toBeTruthy();
    expect(bank.bodies('POST /v1/pix/keys/lookup')).toHaveLength(0);
    await fireEvent.changeText(screen.getByTestId('pix-key-input'), 'ana@exemplo.test');
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(await screen.findByRole('alert')).toBeTruthy();
  });

  it('held offline: says so and keeps the screen; back home', async () => {
    jest.useFakeTimers({ doNotFake: ['nextTick', 'setImmediate'] });
    const bank = bankWith({
      'POST /v1/pix': { status: 200, body: { status: 'in_review', operation: HELD } },
    });
    try {
      await start(bank);
      await toReview('350000');
      bank.on('GET /v1/pix/op-held', () => {
        throw new TypeError('Network request failed');
      });
      await fireEvent.press(screen.getByTestId('pix-confirm'));
      await screen.findByTestId('pix-held');
      await act(async () => {
        await jest.advanceTimersByTimeAsync(5_000);
      });
      expect(
        await screen.findByText('Sem conexão. A análise continua e avisamos quando terminar.'),
      ).toBeTruthy();
      await fireEvent.press(screen.getByRole('button', { name: 'Voltar ao início' }));
      expect(await screen.findByTestId('home')).toBeTruthy();
    } finally {
      jest.useRealTimers();
    }
  });

  it('statement: an error, retry, and a sent Pix opens its receipt', async () => {
    let fail = true;
    const bank = bankWith();
    await start(bank);
    bank.on('GET /v1/me/statement', () =>
      fail
        ? { status: 500, body: { error: 'INTERNAL', message: 'm' } }
        : {
            status: 200,
            body: { balance_brl: '1.00', lines: [], operations: [OP] },
          },
    );
    await fireEvent.press(screen.getByTestId('open-statement'));
    const retry = await screen.findByRole('button', { name: 'Tentar de novo' });
    fail = false;
    await fireEvent.press(retry);
    await fireEvent.press(await screen.findByTestId('row-op-1'));
    expect(await screen.findByTestId('pix-receipt')).toBeTruthy();
  });

  it('Home offline keeps the last balance; pull to refresh reads again', async () => {
    const bank = bankWith();
    await start(bank);
    expect(await screen.findByText('R$\u00A09.200,50')).toBeTruthy();
    bank.on('GET /v1/me', () => {
      throw new TypeError('Network request failed');
    });
    await fireEvent.press(screen.getByTestId('tab-pix'));
    await fireEvent.press(screen.getByTestId('tab-home'));
    await act(async () => undefined);
    const before = bank.calls.filter((c) => c.url.endsWith('/v1/me')).length;
    await fireEvent(screen.getByTestId('home-scroll'), 'refresh');
    expect(bank.calls.filter((c) => c.url.endsWith('/v1/me')).length).toBeGreaterThan(before);
    expect(screen.getByText('R$\u00A09.200,50')).toBeTruthy();
  });
});

describe('tabs', () => {
  it('Início, Pix, Segurança, Você; security details and sign out', async () => {
    const bank = bankWith({
      'GET /v1/security/devices': {
        status: 200,
        body: {
          max_trusted: 2,
          trusted: [
            {
              binding_id: 'b1',
              bound_at: '2026-10-01T12:00:00Z',
              last_seen_at: '2026-12-23T14:00:00Z',
              this_device: true,
            },
          ],
          previous: [],
        },
      },
      'GET /v1/security/logins': {
        status: 200,
        body: [
          {
            occurred_at: '2026-12-23T14:00:00Z',
            result: 'ok',
            factor_family: null,
            region: 'SP',
            this_device: true,
          },
        ],
      },
    });
    await start(bank);
    const tabs = screen.getAllByRole('tab');
    expect(tabs.map((t) => t.props.accessibilityLabel)).toEqual([
      'Início',
      'Pix',
      'Segurança',
      'Você',
    ]);
    expect(screen.getByTestId('tab-home')).toBeSelected();

    await fireEvent.press(screen.getByTestId('tab-pix'));
    expect(await screen.findByTestId('pix-hub')).toBeTruthy();
    expect(screen.getByTestId('tab-pix')).toBeSelected();
    expect(screen.getByText('Seus contatos aparecem aqui depois do primeiro Pix.')).toBeTruthy();

    await fireEvent.press(screen.getByTestId('tab-security'));
    expect(await screen.findByTestId('security-hub')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('sec-devices'));
    expect(await screen.findByText('Este celular')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));
    await fireEvent.press(await screen.findByTestId('sec-logins'));
    expect(await screen.findByText('Últimos 30 dias')).toBeTruthy();
    expect(screen.getByText(/SP/)).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));
    await fireEvent.press(await screen.findByTestId('sec-limits'));
    expect(await screen.findByTestId('sec-limits-screen')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Voltar' }));

    await fireEvent.press(await screen.findByTestId('tab-you'));
    expect(await screen.findByText('Marina Duarte')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('you-security'));
    expect(await screen.findByTestId('security-hub')).toBeTruthy();

    await fireEvent.press(screen.getByTestId('tab-you'));
    jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, b) => b?.[1]?.onPress?.());
    await fireEvent.press(await screen.findByRole('button', { name: 'Sair' }));
    expect(await screen.findByRole('header', { name: 'Boas-vindas à Orla' })).toBeTruthy();
  });

  it('switching the language in Você changes the app copy', async () => {
    const bank = bankWith();
    const store = await start(bank);
    await fireEvent.press(screen.getByTestId('tab-you'));
    await fireEvent.press(await screen.findByRole('radio', { name: 'English' }));
    expect(await screen.findByRole('tab', { name: 'You' })).toBeTruthy();
    expect(store.data.get('orla.pref.locale')).toBe('en-US');
  });
});

describe('Pix follow-ups (ADR-0052 5.7 Q8, Q9, Q11)', () => {
  afterEach(() => jest.restoreAllMocks());

  /** Android back handlers, newest last (BackHandler runs the newest first). */
  function androidBack() {
    jest.replaceProperty(Platform, 'OS', 'android');
    const handlers: (() => boolean)[] = [];
    jest.spyOn(BackHandler, 'addEventListener').mockImplementation((_e, h) => {
      handlers.push(h as () => boolean);
      return { remove: () => handlers.splice(handlers.indexOf(h as () => boolean), 1) };
    });
    return handlers;
  }

  it('Q8: Android back is swallowed while the send is in flight and while it has no answer', async () => {
    const handlers = androidBack();
    const bank = bankWith();
    let release: (() => void) | null = null;
    let n = 0;
    bank.on('POST /v1/pix', () =>
      ++n === 1
        ? { status: 502, body: { error: 'BAD_GATEWAY', message: 'm' } }
        : { status: 200, body: { status: 'completed', operation: OP } },
    );
    const gated: typeof fetch = async (input, init) => {
      if (init?.method === 'POST' && String(input).endsWith('/v1/pix')) {
        await new Promise<void>((resolve) => (release = resolve));
      }
      return bank.impl(input, init);
    };
    await start({ ...bank, impl: gated });
    await toReview('15000');
    const before = handlers.length;
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    // In flight: a back handler that swallows the press.
    expect(handlers.length).toBe(before + 1);
    expect(handlers.at(-1)!()).toBe(true);
    await act(async () => release!());
    expect(
      await screen.findByText('Ainda estamos confirmando. Seu Pix não será enviado duas vezes.'),
    ).toBeTruthy();
    // No answer: still held, and the manual retry resends the same key.
    expect(handlers.at(-1)!()).toBe(true);
    expect(screen.getByTestId('pix-review')).toBeTruthy();
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    await act(async () => release!());
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    const keys = bank.keys('POST /v1/pix');
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  /** A bank whose `POST /v1/pix` waits until the test releases it. */
  function gatedBank(reply: () => { status: number; body?: unknown }) {
    const bank = bankWith();
    bank.on('POST /v1/pix', reply);
    const gates: (() => void)[] = [];
    const impl: typeof fetch = async (input, init) => {
      if (init?.method === 'POST' && String(input).endsWith('/v1/pix')) {
        await new Promise<void>((resolve) => gates.push(resolve));
      }
      return bank.impl(input, init);
    };
    return { bank: { ...bank, impl }, release: () => gates.shift()?.() };
  }

  it('"X" while the send is in flight goes Home; a reopened same draft joins that send', async () => {
    const { bank, release } = gatedBank(() => ({
      status: 200,
      body: { status: 'completed', operation: OP },
    }));
    await start(bank);
    await toReview('15000');
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    const close = screen.getByRole('button', { name: 'Fechar' });
    expect(close).toBeEnabled();
    await fireEvent.press(close);
    expect(await screen.findByTestId('home')).toBeTruthy();
    // The same Pix again while the first send still runs: "Enviar Pix" joins it.
    await toReview('15000');
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    await act(async () => release());
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    expect(bank.keys('POST /v1/pix')).toHaveLength(1);
  });

  it('a late answer after "X" navigates nowhere; the same draft then resumes its key', async () => {
    let n = 0;
    const { bank, release } = gatedBank(() =>
      ++n === 1
        ? { status: 502, body: { error: 'BAD_GATEWAY', message: 'm' } }
        : { status: 200, body: { status: 'completed', operation: OP } },
    );
    await start(bank);
    await toReview('15000');
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
    await act(async () => release());
    // No answer came: Home stays, no review or error pops up.
    expect(screen.getByTestId('home')).toBeTruthy();
    expect(screen.queryByTestId('pix-review')).toBeNull();
    await toReview('15000');
    expect(screen.getByTestId('unconfirmed')).toBeTruthy();
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    await act(async () => release());
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    const keys = bank.keys('POST /v1/pix');
    expect(keys).toHaveLength(2);
    expect(keys[1]).toBe(keys[0]);
  });

  it('a late "sent" after "X" does not open the sent screen over Home', async () => {
    const { bank, release } = gatedBank(() => ({
      status: 200,
      body: { status: 'completed', operation: OP },
    }));
    await start(bank);
    await toReview('15000');
    await act(async () => {
      fireEvent.press(screen.getByTestId('pix-confirm'));
    });
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    await screen.findByTestId('home');
    await act(async () => release());
    expect(screen.getByTestId('home')).toBeTruthy();
    expect(screen.queryByTestId('pix-sent')).toBeNull();
  });

  it('Q9: a floor-only step-up gets the routine sentence; a floor-only deny the floor variant', async () => {
    const bank = bankWith({
      'POST /v1/pix': {
        status: 200,
        body: {
          status: 'challenge_required',
          why_category: 'security_floor',
          challenge: { ...OTP, dispatched: true, why_category: 'security_floor' },
        },
      },
    });
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId('challenge-why')).toHaveTextContent(
      'Esta é uma confirmação de rotina para este Pix.',
    );
    expect(
      screen.queryByText('Por precaução, estamos fazendo uma checagem a mais agora.'),
    ).toBeNull();
    jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, b) => b?.[1]?.onPress?.());
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    await screen.findByTestId('pix-review');
    bank.on('POST /v1/pix', {
      status: 200,
      body: {
        status: 'denied',
        why_category: 'security_floor',
        operation: { ...OP, status: 'denied' },
      },
    });
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId('pix-denied-floor')).toBeTruthy();
    expect(screen.getByRole('header', { name: 'Não conseguimos concluir este Pix' })).toBeTruthy();
    expect(screen.queryByTestId('money-safe')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Tentar de novo' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Não fui eu: proteger minha conta' })).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Falar com a gente' }));
    expect(await screen.findByTestId('coming-soon')).toBeTruthy();
  });

  /** A send that gets no answer, then the review is closed (the send stays pending). */
  async function unansweredThenHome(bank: ReturnType<typeof bankWith>) {
    await start(bank);
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    await screen.findByTestId('unconfirmed');
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
  }

  it('Q11: a different Pix over an unanswered send asks first; cancel opens the statement', async () => {
    const bank = bankWith({
      'POST /v1/pix': { status: 502, body: { error: 'BAD_GATEWAY', message: 'm' } },
    });
    await unansweredThenHome(bank);
    const alert = jest.spyOn(Alert, 'alert').mockImplementation((title, body, buttons) => {
      expect(title).toBe('Começar um novo Pix?');
      expect(body).toBe(
        'Ainda não temos a resposta do Pix anterior, e ele pode já ter sido enviado. Confira seu extrato antes de fazer outro.',
      );
      expect(buttons?.map((b) => b.text)).toEqual(['Conferir o Pix anterior', 'Fazer o novo Pix']);
      buttons?.[0]?.onPress?.();
    });
    await fireEvent.press(await screen.findByTestId('action-pix'));
    await fireEvent.changeText(await screen.findByTestId('pix-key-input'), '(11) 98765-4321');
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    await fireEvent.press(await screen.findByRole('button', { name: 'Sim, continuar' }));
    await screen.findByTestId('pix-amount');
    for (const d of '20000') await fireEvent.press(screen.getByTestId(`amount-key-${d}`));
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(alert).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId('statement')).toBeTruthy();
    expect(bank.keys('POST /v1/pix')).toHaveLength(1);
  });

  it('Q11: confirming starts the new Pix under a new key; the same draft resumes without asking', async () => {
    const bank = bankWith({
      'POST /v1/pix': { status: 502, body: { error: 'BAD_GATEWAY', message: 'm' } },
    });
    await unansweredThenHome(bank);
    const alert = jest
      .spyOn(Alert, 'alert')
      .mockImplementation((_t, _m, buttons) => buttons?.[1]?.onPress?.());
    // The same recipient and amount: no dialog, the review resumes the pending key.
    await toReview('15000');
    expect(alert).not.toHaveBeenCalled();
    expect(screen.getByTestId('unconfirmed')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    await screen.findByTestId('home');
    // A different amount: the dialog, then "Fazer o novo Pix" opens a fresh review.
    bank.on('POST /v1/pix', { status: 200, body: { status: 'completed', operation: OP } });
    await toReview('20000');
    expect(alert).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('unconfirmed')).toBeNull();
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    const keys = bank.keys('POST /v1/pix');
    expect(keys).toHaveLength(2);
    expect(keys[1]).not.toBe(keys[0]);
    expect(bank.bodies('POST /v1/pix')[1]).toMatchObject({ amount_brl: '200.00' });
  });
});

describe('QA 5.7b Q8: the hold never traps the person', () => {
  afterEach(() => jest.restoreAllMocks());

  it('Android: close works while unanswered, and no back handler outlives the review', async () => {
    jest.replaceProperty(Platform, 'OS', 'android');
    const handlers: (() => boolean)[] = [];
    jest.spyOn(BackHandler, 'addEventListener').mockImplementation((_e, h) => {
      handlers.push(h as () => boolean);
      return { remove: () => handlers.splice(handlers.indexOf(h as () => boolean), 1) };
    });
    const bank = bankWith({
      'POST /v1/pix': { status: 502, body: { error: 'BAD_GATEWAY', message: 'm' } },
    });
    await start(bank);
    const baseline = handlers.length;
    await toReview('15000');
    expect(handlers.length).toBe(baseline);
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    await screen.findByTestId('unconfirmed');
    expect(handlers.length).toBe(baseline + 1);
    await fireEvent.press(screen.getByRole('button', { name: 'Fechar' }));
    expect(await screen.findByTestId('home')).toBeTruthy();
    expect(handlers.length).toBe(baseline);
    // Back to the same draft, then the answer arrives: the hold is released on the result.
    bank.on('POST /v1/pix', { status: 200, body: { status: 'completed', operation: OP } });
    await toReview('15000');
    expect(handlers.length).toBe(baseline + 1);
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    expect(await screen.findByTestId('pix-sent')).toBeTruthy();
    expect(handlers.length).toBe(baseline);
    const keys = bank.keys('POST /v1/pix');
    expect(keys).toHaveLength(2);
    expect(keys[1]).toBe(keys[0]);
  });

  it('a send answered with an error releases the hold', async () => {
    jest.replaceProperty(Platform, 'OS', 'android');
    const handlers: (() => boolean)[] = [];
    jest.spyOn(BackHandler, 'addEventListener').mockImplementation((_e, h) => {
      handlers.push(h as () => boolean);
      return { remove: () => handlers.splice(handlers.indexOf(h as () => boolean), 1) };
    });
    const bank = bankWith({
      'POST /v1/pix': { status: 422, body: { error: 'INVALID_AMOUNT', message: 'm' } },
    });
    await start(bank);
    const baseline = handlers.length;
    await toReview('15000');
    await fireEvent.press(screen.getByTestId('pix-confirm'));
    await act(async () => undefined);
    expect(screen.getByTestId('pix-review')).toBeTruthy();
    expect(screen.queryByTestId('unconfirmed')).toBeNull();
    expect(handlers.length).toBe(baseline);
    expect(screen.getByRole('button', { name: 'Fechar' })).not.toBeDisabled();
  });
});
