import { act, fireEvent, screen } from '@testing-library/react-native';
import { useState } from 'react';
import { AccessibilityInfo } from 'react-native';

import type { Operation, Recipient } from '../../api/types';
import { MemoryStore } from '../../test/fakes';
import { renderScreen } from '../../test/render';
import { AppPrefs, PREF_KEYS } from '../../flow/prefs';
import { activityRows } from '../../pix/activity';
import {
  AmountInput,
  digitsToMoney,
  MAX_AMOUNT_DIGITS,
  normalizeDigits,
  parsePastedAmount,
} from '../../ui';
import { HomeScreen, type HomeScreenProps } from '../HomeScreen';
import { StatementScreen } from '../StatementScreen';
import {
  DevicesScreen,
  LimitsScreen,
  LoginsScreen,
  loginRowKey,
  SecurityHubScreen,
  thisPhoneLabel,
} from '../security/SecurityScreens';
import { amountNotices, PixAmountScreen } from './PixAmountScreen';
import { PixDeniedScreen, variantCopy } from './PixDeniedScreen';
import { minutesLeft, PixHeldScreen } from './PixHeldScreen';
import { authenticationOf } from './PixReceiptScreen';
import { DECIDING_AFTER_MS, PixReviewScreen, SLOW_AFTER_MS } from './PixReviewScreen';
import { PixSentScreen } from './PixSentScreen';
import { lastDigits } from './RecipientCard';

const RECIPIENT: Recipient = {
  key_type: 'cpf',
  masked_key: '***.123.456-**',
  name: 'Ana P.',
  masked_document: '***.123.456-**',
  bank: 'Banco Exemplo 001',
};
const OP: Operation = {
  operation_id: 'op-1',
  kind: 'pix',
  status: 'completed',
  amount_brl: '1250.00',
  created_at: '2026-12-23T14:22:00Z',
  review_deadline: '2026-12-23T14:52:00Z',
  result: null,
  details: { recipient_name: 'Ana P.' },
};
const LIMITS = {
  day: { per_pix_brl: '5000.00', per_day_brl: '20000.00' },
  night: { per_pix_brl: '1000.00', per_day_brl: '1000.00' },
};

describe('AmountInput: cents first', () => {
  function Harness({ capture }: { capture: { change: jest.Mock; complete: jest.Mock } }) {
    const [digits, setDigits] = useState('');
    return <AmountInput digits={digits} onChange={setDigits} capture={capture} />;
  }
  const capture = () => ({ change: jest.fn(), complete: jest.fn() });

  it('each digit shifts in from the right, and the amount is read as currency', async () => {
    const c = capture();
    await renderScreen(<Harness capture={c} />);
    for (const d of '125000') await fireEvent.press(screen.getByTestId(`amount-key-${d}`));
    expect(screen.getByLabelText('Valor: R$\u00A01.250,00')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('amount-key-del'));
    expect(screen.getByLabelText('Valor: R$\u00A0125,00')).toBeTruthy();
    // Cadence sees lengths only, never which digit.
    expect(c.change.mock.calls.slice(0, 3)).toEqual([
      [0, 1],
      [1, 2],
      [2, 3],
    ]);
    expect(c.change).toHaveBeenLastCalledWith(6, 5);
  });

  it('a leading zero is ignored and the maximum stops more digits', async () => {
    const c = capture();
    await renderScreen(<Harness capture={c} />);
    await fireEvent.press(screen.getByTestId('amount-key-0'));
    expect(c.change).not.toHaveBeenCalled();
    for (let i = 0; i < MAX_AMOUNT_DIGITS + 2; i++) {
      await fireEvent.press(screen.getByTestId('amount-key-9'));
    }
    expect(screen.getByLabelText('Valor: R$\u00A09.999.999,99')).toBeTruthy();
  });

  it('a paste into an empty amount reads as reais; typing after is cents', async () => {
    await renderScreen(<Harness capture={capture()} />);
    await fireEvent.changeText(screen.getByTestId('amount-field'), 'R$ 1.250,5');
    expect(screen.getByLabelText('Valor: R$\u00A01.250,50')).toBeTruthy();
    await fireEvent.changeText(screen.getByTestId('amount-field'), 'R$\u00A01.250,503');
    expect(screen.getByLabelText('Valor: R$\u00A012.505,03')).toBeTruthy();
  });

  it('a paste above the maximum is refused and keeps the amount', async () => {
    const c = capture();
    await renderScreen(<Harness capture={c} />);
    await fireEvent.press(screen.getByTestId('amount-key-5'));
    await fireEvent.changeText(screen.getByTestId('amount-field'), 'R$\u00A00,05 12.345.678,90');
    expect(screen.getByLabelText('Valor: R$\u00A00,05')).toBeTruthy();
  });

  it('helpers', () => {
    expect(normalizeDigits('00a12')).toBe('12');
    expect(digitsToMoney('')).toBe('0.00');
    expect(digitsToMoney('5')).toBe('0.05');
    expect(digitsToMoney('125000')).toBe('1250.00');
    expect(parsePastedAmount('50')).toBe('5000');
    expect(parsePastedAmount('12.5')).toBe('1250');
    expect(parsePastedAmount('1.250,00')).toBe('125000');
    expect(parsePastedAmount('1,250.00')).toBe('125000');
    expect(parsePastedAmount('abc')).toBeNull();
  });
});

describe('PIX-10 amount', () => {
  it('notices: over the balance, over the limit of the period, the new-account rule', () => {
    const base = {
      balance: '1000.00',
      limits: LIMITS,
      period: 'day' as const,
      sentLast24hCents: 0,
    };
    expect(amountNotices({ ...base, cents: 0 })).toEqual([]);
    expect(amountNotices({ ...base, cents: 50000 })).toEqual([]);
    expect(amountNotices({ ...base, cents: 200000 })).toEqual(['over_balance']);
    expect(amountNotices({ ...base, period: 'night', balance: null, cents: 200000 })).toEqual([
      'over_limit',
    ]);
    expect(
      amountNotices({ ...base, balance: null, cents: 100000, sentLast24hCents: 250000 }),
    ).toEqual(['new_account_review']);
    expect(amountNotices({ ...base, limits: null, balance: null, cents: 9 })).toEqual([]);
  });

  it('blocks over the balance or the limit; the review rule only informs', async () => {
    const onContinue = jest.fn();
    const adjust = jest.fn();
    const props = {
      recipientName: 'Ana P.',
      onDigits: jest.fn(),
      capture: { change: jest.fn(), complete: jest.fn() },
      balance: '1000.00',
      limits: LIMITS,
      period: 'night' as const,
      sentLast24hCents: 290000,
      onContinue,
      onBack: jest.fn(),
      onAdjustLimit: adjust,
      onSchedule: jest.fn(),
    };
    const { rerender } = await renderScreen(<PixAmountScreen {...props} digits="200000" />);
    expect(screen.getByTestId('notice-over-balance')).toBeTruthy();
    expect(screen.getByText('Acima do seu limite de Pix à noite.')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Ajustar limite' }));
    expect(adjust).toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(onContinue).not.toHaveBeenCalled();
    await rerender(<PixAmountScreen {...props} period="day" digits="50000" />);
    expect(screen.getByTestId('notice-new-account')).toHaveTextContent(/até 30 minutos/);
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(onContinue).toHaveBeenCalled();
    await rerender(<PixAmountScreen {...props} period="day" digits="" />);
    await fireEvent.press(screen.getByRole('button', { name: 'Continuar' }));
    expect(onContinue).toHaveBeenCalledTimes(1);
  });
});

describe('PIX-12 review', () => {
  const props = {
    recipient: RECIPIENT,
    amount: '1250.00',
    onConfirm: jest.fn(),
    onEdit: jest.fn(),
    onClose: jest.fn(),
    onAdjustLimit: jest.fn(),
  };

  it('the summary is read as one sentence; progress lines while deciding', async () => {
    jest.useFakeTimers();
    try {
      const { rerender } = await renderScreen(
        <PixReviewScreen {...props} busy={false} notice={{ kind: 'none' }} />,
      );
      expect(screen.getByLabelText('Enviar R$\u00A01.250,00 para Ana P.')).toBeTruthy();
      await rerender(<PixReviewScreen {...props} busy notice={{ kind: 'none' }} />);
      expect(screen.queryByTestId('review-progress')).toBeNull();
      await act(async () => {
        jest.advanceTimersByTime(DECIDING_AFTER_MS);
      });
      expect(screen.getByTestId('review-progress')).toHaveTextContent(
        'Confirmando com segurança...',
      );
      await act(async () => {
        jest.advanceTimersByTime(SLOW_AFTER_MS);
      });
      expect(screen.getByTestId('review-progress')).toHaveTextContent(/^Está demorando/);
      await rerender(<PixReviewScreen {...props} busy={false} notice={{ kind: 'none' }} />);
      expect(screen.queryByTestId('review-progress')).toBeNull();
    } finally {
      jest.useRealTimers();
    }
  });

  it('notices: funds, limit at night, an error', async () => {
    const { rerender } = await renderScreen(
      <PixReviewScreen {...props} busy={false} notice={{ kind: 'insufficient_funds' }} />,
    );
    expect(screen.getByText('Valor maior que seu saldo disponível.')).toBeTruthy();
    await rerender(
      <PixReviewScreen {...props} busy={false} notice={{ kind: 'over_limit', period: 'night' }} />,
    );
    expect(screen.getByText('Acima do seu limite de Pix à noite.')).toBeTruthy();
    await rerender(
      <PixReviewScreen
        {...props}
        busy={false}
        notice={{ kind: 'error', error: { title: 'common.error.generic.title' } }}
      />,
    );
    expect(screen.getByRole('alert')).toBeTruthy();
  });
});

describe('PIX-23/24/25 outcome screens', () => {
  it('sent: the amount, released note only after a review', async () => {
    const actions = { onReceipt: jest.fn(), onAnother: jest.fn(), onHome: jest.fn() };
    const { rerender } = await renderScreen(
      <PixSentScreen operation={OP} released={false} {...actions} />,
    );
    expect(screen.getByLabelText('Valor: R$\u00A01.250,00')).toBeTruthy();
    expect(screen.queryByTestId('released-note')).toBeNull();
    // No release time from the bank: no made-up time.
    await rerender(<PixSentScreen operation={OP} released {...actions} />);
    expect(screen.getByTestId('released-note')).toHaveTextContent('Liberado depois da análise.');
    expect(screen.getByText('Liberado depois da análise.')).toBeVisible();
    await rerender(
      <PixSentScreen
        operation={{ ...OP, released_at: '2026-12-23T14:40:00' }}
        released
        {...actions}
      />,
    );
    expect(screen.getByTestId('released-note')).toHaveTextContent(
      'Liberado depois da análise, às 14:40.',
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Fazer outro Pix' }));
    expect(actions.onAnother).toHaveBeenCalled();
  });

  it.each(['a', 'b', 'c', 'd', 'limit', 'funds'] as const)(
    'denied %s: the money is safe, never "fraude"',
    async (variant) => {
      const actions = {
        onRetry: jest.fn(),
        onHome: jest.fn(),
        onTalk: jest.fn(),
        onNotMe: jest.fn(),
        onAdjustLimit: jest.fn(),
      };
      await renderScreen(<PixDeniedScreen variant={variant} period="day" {...actions} />);
      expect(screen.getByTestId(`pix-denied-${variant}`)).toBeTruthy();
      expect(screen.getByTestId('money-safe')).toHaveTextContent(
        'Seu dinheiro continua na sua conta.',
      );
      expect(screen.queryByText(/fraude/i)).toBeNull();
      const copy = variantCopy(variant, 'day');
      expect(Boolean(screen.queryByRole('button', { name: 'Tentar de novo' }))).toBe(copy.retry);
      expect(
        Boolean(screen.queryByRole('button', { name: 'Não fui eu: proteger minha conta' })),
      ).toBe(copy.notMe);
      if (variant === 'limit') {
        await fireEvent.press(screen.getByRole('button', { name: 'Ajustar limite' }));
        expect(actions.onAdjustLimit).toHaveBeenCalled();
      }
    },
  );

  it('denied by the floor alone: neutral, money safe in the body, talk to us only (5.7 Q9)', async () => {
    const actions = {
      onRetry: jest.fn(),
      onHome: jest.fn(),
      onTalk: jest.fn(),
      onNotMe: jest.fn(),
      onAdjustLimit: jest.fn(),
    };
    await renderScreen(<PixDeniedScreen variant="floor" period="day" {...actions} />);
    expect(screen.getByRole('header', { name: 'Não conseguimos concluir este Pix' })).toBeTruthy();
    expect(
      screen.getByText(
        'Por segurança, este Pix não foi feito. Seu dinheiro continua na sua conta. Se você precisa fazer este Pix, fale com a gente.',
      ),
    ).toBeTruthy();
    // The body already says the money stayed: not a second time.
    expect(screen.queryByTestId('money-safe')).toBeNull();
    expect(screen.queryByText('Seu dinheiro continua na sua conta.')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Tentar de novo' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Não fui eu: proteger minha conta' })).toBeNull();
    expect(screen.queryByText(/fraude/i)).toBeNull();
    await fireEvent.press(screen.getByRole('button', { name: 'Falar com a gente' }));
    expect(actions.onTalk).toHaveBeenCalled();
    expect(variantCopy('floor', 'day')).toMatchObject({ calm: true, retry: false, notMe: false });
  });

  it('the night limit has its own body', () => {
    expect(variantCopy('limit', 'night').body).toBe('pix.amount.over_limit_night');
  });

  it('held: absolute deadline, remaining minutes, announced at 10 and 5, offline line', async () => {
    const announce = jest.spyOn(AccessibilityInfo, 'announceForAccessibility');
    const start = Date.parse('2026-12-23T14:22:00Z');
    const props = {
      operation: { ...OP, status: 'in_review' as const },
      why: null,
      onHome: jest.fn(),
      onCancel: jest.fn(),
    };
    const { rerender } = await renderScreen(
      <PixHeldScreen {...props} now={start} offline={false} />,
    );
    expect(screen.getByTestId('held-remaining')).toHaveTextContent('Faltam 30 min');
    expect(announce).not.toHaveBeenCalled();
    await rerender(<PixHeldScreen {...props} now={start + 20 * 60000} offline={false} />);
    expect(announce).toHaveBeenLastCalledWith('Faltam 10 minutos para a resposta.');
    await rerender(<PixHeldScreen {...props} now={start + 29 * 60000} offline />);
    expect(screen.getByTestId('held-remaining')).toHaveTextContent('Falta 1 min');
    expect(
      screen.getByText('Sem conexão. A análise continua e avisamos quando terminar.'),
    ).toBeTruthy();
    await rerender(
      <PixHeldScreen
        {...props}
        operation={{ ...props.operation, review_deadline: null }}
        now={start}
        offline={false}
      />,
    );
    expect(screen.queryByTestId('held-remaining')).toBeNull();
    announce.mockRestore();
  });

  it('helpers', () => {
    expect(minutesLeft(null, 0)).toBeNull();
    expect(minutesLeft('nope', 0)).toBeNull();
    expect(minutesLeft('2026-12-23T14:52:00Z', Date.parse('2026-12-23T15:00:00Z'))).toBe(0);
    expect(authenticationOf('op-1')).toBe('OP1');
    expect(lastDigits('+5511•••••4321')).toBe('4321');
  });
});

describe('HOME-01 and HOME-02', () => {
  const statement = {
    balance_brl: '1000.00',
    lines: [],
    operations: [
      { ...OP, status: 'in_review' as const, operation_id: 'held' },
      { ...OP, operation_id: 'old', created_at: '2026-12-01T12:00:00Z' },
    ],
  };
  const rows = activityRows(statement);
  const base: HomeScreenProps = {
    firstName: 'Marina',
    balance: { kind: 'ready', balance: '12500.00', updatedAt: Date.parse('2026-12-23T14:00:00Z') },
    activity: { kind: 'ready', rows, held: statement.operations[0]! },
    hidden: false,
    protection: 'ok',
    offline: false,
    refreshing: false,
    onRefresh: jest.fn(),
    onToggleHidden: jest.fn(),
    onRetry: jest.fn(),
    onPix: jest.fn(),
    onStatement: jest.fn(),
    onOpenRow: jest.fn(),
    onOpenHeld: jest.fn(),
    onProtected: jest.fn(),
    onShowcase: jest.fn(),
  };

  it('balance, hide, held card, protection, products', async () => {
    const { rerender } = await renderScreen(<HomeScreen {...base} />);
    expect(screen.getByLabelText('Saldo: R$\u00A012.500,00')).toBeTruthy();
    expect(screen.getByTestId('synthetic-badge')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('held-card'));
    expect(base.onOpenHeld).toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('protected-card'));
    expect(base.onProtected).toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('action-credit'));
    expect(base.onShowcase).toHaveBeenCalledWith('credit');
    await fireEvent.press(screen.getByTestId('row-old'));
    expect(base.onOpenRow).toHaveBeenCalled();
    await fireEvent.press(screen.getByRole('switch', { name: 'Ocultar saldo' }));
    expect(base.onToggleHidden).toHaveBeenCalled();
    await rerender(<HomeScreen {...base} hidden protection="attention" />);
    expect(screen.getByLabelText('Saldo oculto')).toBeTruthy();
    expect(screen.getByText('Mudança recente na sua conta')).toBeTruthy();
  });

  it('loading, error, offline and empty states', async () => {
    const { rerender } = await renderScreen(
      <HomeScreen {...base} balance={{ kind: 'loading' }} activity={{ kind: 'loading' }} />,
    );
    expect(screen.getAllByLabelText('Carregando').length).toBeGreaterThan(0);
    await rerender(
      <HomeScreen
        {...base}
        balance={{ kind: 'error' }}
        activity={{ kind: 'error' }}
        protection="basic"
      />,
    );
    expect(screen.getByText('Não conseguimos mostrar seu saldo agora.')).toBeTruthy();
    await fireEvent.press(screen.getAllByRole('button', { name: 'Tentar de novo' })[0]!);
    expect(base.onRetry).toHaveBeenCalled();
    await rerender(
      <HomeScreen {...base} offline activity={{ kind: 'ready', rows: [], held: null }} />,
    );
    // Offline: a Pix cannot start (home.md); the cached balance stays.
    expect(screen.getByRole('button', { name: 'Fazer um Pix' })).toBeDisabled();
    await rerender(<HomeScreen {...base} activity={{ kind: 'ready', rows: [], held: null }} />);
    expect(screen.getByTestId('activity-empty')).toBeTruthy();
    await fireEvent.press(screen.getByRole('button', { name: 'Fazer um Pix' }));
    expect(base.onPix).toHaveBeenCalled();
  });

  it('statement: groups, filters, states', async () => {
    const onFilter = jest.fn();
    const props = {
      filter: 'all' as const,
      hidden: false,
      now: Date.parse('2026-12-23T15:00:00Z'),
      onFilter,
      onOpen: jest.fn(),
      onRetry: jest.fn(),
      onBack: jest.fn(),
    };
    const { rerender } = await renderScreen(
      <StatementScreen {...props} state={{ kind: 'loading' }} />,
    );
    expect(screen.getAllByLabelText('Carregando').length).toBeGreaterThan(0);
    await rerender(<StatementScreen {...props} state={{ kind: 'error' }} />);
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(props.onRetry).toHaveBeenCalled();
    await rerender(<StatementScreen {...props} hidden state={{ kind: 'ready', rows }} />);
    expect(screen.getByTestId('row-held')).toBeTruthy();
    await fireEvent.press(screen.getByRole('radio', { name: 'Saídas' }));
    expect(onFilter).toHaveBeenCalledWith('out');
    await rerender(<StatementScreen {...props} filter="in" state={{ kind: 'ready', rows }} />);
    expect(screen.getByTestId('statement-empty')).toBeTruthy();
  });
});

describe('Security center', () => {
  it('hub rows and protection', async () => {
    const props = {
      trustedCount: 1,
      onReport: jest.fn(),
      onDevices: jest.fn(),
      onLogins: jest.fn(),
      onLimits: jest.fn(),
      onSignals: jest.fn(),
      onSoon: jest.fn(),
    };
    const { rerender } = await renderScreen(<SecurityHubScreen {...props} protection="ok" />);
    await fireEvent.press(screen.getByTestId('sec-report'));
    await fireEvent.press(screen.getByTestId('open-signals'));
    expect(props.onReport).toHaveBeenCalled();
    expect(props.onSignals).toHaveBeenCalled();
    await rerender(<SecurityHubScreen {...props} trustedCount={null} protection="basic" />);
    expect(screen.getByTestId('security-hub')).toBeTruthy();
  });

  it('devices, logins and limits: loading, error, ready', async () => {
    const common = { onRetry: jest.fn(), onBack: jest.fn() };
    const { rerender } = await renderScreen(
      <DevicesScreen
        {...common}
        state={{ kind: 'error' }}
        thisLabel="Android 15"
        onUntrust={jest.fn()}
      />,
    );
    await fireEvent.press(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(common.onRetry).toHaveBeenCalled();
    await rerender(
      <DevicesScreen
        {...common}
        thisLabel="Android 15"
        onUntrust={jest.fn()}
        state={{
          kind: 'ready',
          value: {
            max_trusted: 2,
            trusted: [
              {
                binding_id: 'a',
                bound_at: OP.created_at,
                last_seen_at: OP.created_at,
                this_device: true,
              },
              {
                binding_id: 'b',
                bound_at: OP.created_at,
                last_seen_at: OP.created_at,
                this_device: false,
              },
            ],
            previous: [
              {
                binding_id: 'c',
                bound_at: OP.created_at,
                last_seen_at: OP.created_at,
                this_device: false,
                unbound_at: OP.created_at,
              },
            ],
          },
        }}
      />,
    );
    expect(screen.getByText('Android 15')).toBeTruthy();
    expect(screen.getByText('CELULARES ANTERIORES')).toBeTruthy();

    await rerender(
      <LoginsScreen {...common} state={{ kind: 'ready', value: [] }} onNotMe={jest.fn()} />,
    );
    expect(screen.getByTestId('logins-empty')).toBeTruthy();
    await rerender(
      <LoginsScreen
        {...common}
        onNotMe={jest.fn()}
        state={{
          kind: 'ready',
          value: [
            {
              occurred_at: OP.created_at,
              result: 'blocked',
              factor_family: null,
              region: null,
              this_device: false,
            },
            {
              occurred_at: OP.created_at,
              result: 'confirmed',
              factor_family: 'face',
              region: 'São Paulo',
              this_device: true,
            },
          ],
        }}
      />,
    );
    expect(screen.getByText('Tentativa não autorizada')).toBeTruthy();
    expect(screen.getByText(/Região não disponível/)).toBeTruthy();

    await rerender(<LimitsScreen {...common} state={{ kind: 'loading' }} onAdjust={jest.fn()} />);
    expect(screen.getAllByLabelText('Carregando').length).toBeGreaterThan(0);
    await rerender(
      <LimitsScreen {...common} state={{ kind: 'ready', value: LIMITS }} onAdjust={jest.fn()} />,
    );
    expect(screen.getByTestId('sec-limits-screen')).toBeTruthy();
  });

  it('labels', () => {
    expect(thisPhoneLabel('ios', 18)).toMatch(/18/);
    expect(thisPhoneLabel('android', null)).toMatch(/Android/);
    const line = { occurred_at: '', region: null, this_device: false };
    expect(loginRowKey({ ...line, result: 'ok', factor_family: null })).toBe('sec.logins.row.ok');
    expect(loginRowKey({ ...line, result: 'confirmed', factor_family: 'code' })).toBe(
      'sec.logins.row.confirmed_code',
    );
    expect(loginRowKey({ ...line, result: 'confirmed', factor_family: 'password' })).toBe(
      'sec.logins.row.confirmed_password',
    );
    expect(loginRowKey({ ...line, result: 'blocked', factor_family: null })).toBe(
      'sec.logins.row.blocked',
    );
  });
});

describe('app preferences', () => {
  it('load defaults, keep choices, tell subscribers, survive a failing store', async () => {
    const store = new MemoryStore();
    const prefs = await AppPrefs.load(store);
    expect(prefs.current).toEqual({ theme: 'system', locale: null });
    const seen = jest.fn();
    const off = prefs.subscribe(seen);
    await prefs.setTheme('dark');
    await prefs.setLocale('en-US');
    expect(seen).toHaveBeenLastCalledWith({ theme: 'dark', locale: 'en-US' });
    off();
    await prefs.setTheme('light');
    expect(seen).toHaveBeenCalledTimes(2);
    expect(store.data.get(PREF_KEYS.theme)).toBe('light');
    expect((await AppPrefs.load(store)).current).toEqual({ theme: 'light', locale: 'en-US' });
    store.data.set(PREF_KEYS.theme, 'neon');
    expect((await AppPrefs.load(store)).current.theme).toBe('system');
    const broken = { ...store, get: () => Promise.reject(new Error('locked')) };
    expect((await AppPrefs.load(broken as unknown as MemoryStore)).current).toEqual({
      theme: 'system',
      locale: null,
    });
  });
});
