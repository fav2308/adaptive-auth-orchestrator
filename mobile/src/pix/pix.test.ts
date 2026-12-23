import type { Devices, Statement } from '../api/types';
import { dayOf, formatDateTime, formatTime } from '../format/date';
import { fromCents, InvalidMoneyError, toCents } from '../format/money';
import { activityRows, filterRows, heldPix, pixOutLast24hCents, protectionState } from './activity';
import { checkKey, invalidTypeOf, isValidCpf } from './keys';
import { brasiliaHour, periodAt, reviewMinutes } from './period';

describe('Pix keys', () => {
  it('validates CPF check digits', () => {
    expect(isValidCpf('52998224725')).toBe(true);
    expect(isValidCpf('52998224724')).toBe(false);
    expect(isValidCpf('11111111111')).toBe(false);
    expect(isValidCpf('123')).toBe(false);
  });

  it.each([
    ['', { kind: 'empty' }],
    ['52998224725', { kind: 'valid', type: 'cpf', normalized: '52998224725' }],
    ['529.982.247-25', { kind: 'valid', type: 'cpf', normalized: '52998224725' }],
    ['529.982.247-24', { kind: 'invalid', type: 'cpf' }],
    ['(11) 98765-4321', { kind: 'valid', type: 'phone', normalized: '+5511987654321' }],
    ['+55 11 98765-4321', { kind: 'valid', type: 'phone', normalized: '+5511987654321' }],
    ['11987654321', { kind: 'valid', type: 'phone', normalized: '+5511987654321' }],
    ['1133334444', { kind: 'valid', type: 'phone', normalized: '+551133334444' }],
    ['+1 555 0100', { kind: 'typing', type: 'phone' }],
    ['(11) 9876', { kind: 'typing', type: 'phone' }],
    ['ana@exemplo.test', { kind: 'valid', type: 'email', normalized: 'ana@exemplo.test' }],
    ['ana@', { kind: 'typing', type: 'email' }],
    [
      '6D0C5C3E-0B1A-4C5E-9F00-0000000B0057',
      { kind: 'valid', type: 'random', normalized: '6d0c5c3e-0b1a-4c5e-9f00-0000000b0057' },
    ],
    ['6d0c5c3e-0b1a', { kind: 'typing', type: 'random' }],
    ['12345678000195', { kind: 'valid', type: 'cnpj', normalized: '12345678000195' }],
    ['123456789012', { kind: 'typing', type: 'cnpj' }],
    ['123', { kind: 'typing', type: 'cpf' }],
    ['olá mundo', { kind: 'typing', type: null }],
  ])('%s', (input, expected) => {
    expect(checkKey(input)).toEqual(expected);
  });

  it('says which format to check', () => {
    expect(invalidTypeOf({ kind: 'invalid', type: 'cpf' })).toBe('cpf');
    expect(invalidTypeOf({ kind: 'typing', type: 'email' })).toBe('email');
    expect(invalidTypeOf({ kind: 'typing', type: null })).toBe('cpf');
    expect(invalidTypeOf({ kind: 'empty' })).toBe('cpf');
  });
});

describe('Pix limit period (Brasília, UTC-3)', () => {
  it.each([
    [Date.UTC(2026, 11, 23, 8, 59), 5, 'night'],
    [Date.UTC(2026, 11, 23, 9, 0), 6, 'day'],
    [Date.UTC(2026, 11, 23, 22, 59), 19, 'day'],
    [Date.UTC(2026, 11, 23, 23, 0), 20, 'night'],
    [Date.UTC(2026, 11, 24, 2, 0), 23, 'night'],
  ])('%s', (now, hour, period) => {
    expect(brasiliaHour(now)).toBe(hour);
    expect(periodAt(now)).toBe(period);
  });

  it('a held Pix waits 30 minutes by day and 60 at night', () => {
    expect(reviewMinutes('day')).toBe(30);
    expect(reviewMinutes('night')).toBe(60);
  });
});

const NOW = Date.UTC(2026, 11, 23, 15);
const op = (id: string, extra: object) => ({
  operation_id: id,
  kind: 'pix' as const,
  status: 'completed' as const,
  amount_brl: '100.00',
  created_at: '2026-12-23T12:00:00Z',
  details: { recipient_name: 'João S.' },
  ...extra,
});

const STATEMENT: Statement = {
  balance_brl: '1000.00',
  lines: [
    {
      kind: 'opening_credit',
      amount_brl: '1000.00',
      created_at: '2026-12-20T12:00:00Z',
      operation_id: null,
    },
    {
      kind: 'pix_out',
      amount_brl: '-100.00',
      created_at: '2026-12-23T12:00:00Z',
      operation_id: 'a',
    },
    {
      kind: 'pix_hold',
      amount_brl: '-3500.00',
      created_at: '2026-12-23T13:00:00Z',
      operation_id: 'b',
    },
    {
      kind: 'pix_hold_release',
      amount_brl: '3500.00',
      created_at: '2026-12-23T13:30:00Z',
      operation_id: 'b',
    },
    {
      kind: 'pix_out',
      amount_brl: '-3500.00',
      created_at: '2026-12-23T13:30:00Z',
      operation_id: 'b',
    },
    {
      kind: 'pix_out',
      amount_brl: '-999.00',
      created_at: '2026-12-21T12:00:00Z',
      operation_id: 'old',
    },
    {
      kind: 'credit_disbursement',
      amount_brl: '5000.00',
      created_at: '2026-12-23T14:00:00Z',
      operation_id: 'c',
    },
  ],
  operations: [
    op('a', {}),
    op('b', { created_at: '2026-12-23T13:00:00Z', status: 'in_review', amount_brl: '3500.00' }),
    op('c', {
      kind: 'credit',
      created_at: '2026-12-23T14:00:00Z',
      amount_brl: '5000.00',
      details: {},
    }),
    op('d', { created_at: '2026-12-23T11:00:00Z', status: 'denied' }),
    op('e', { created_at: '2026-12-23T10:00:00Z', status: 'awaiting_challenge' }),
  ],
};

describe('activity and statement', () => {
  it('rows newest first: direction, signed amount, status', () => {
    const rows = activityRows(STATEMENT);
    expect(rows.map((r) => [r.id, r.direction, r.amount, r.status, r.name])).toEqual([
      ['c', 'in', '5000.00', 'done', null],
      ['b', 'out', '-3500.00', 'review', 'João S.'],
      ['a', 'out', '-100.00', 'done', 'João S.'],
      ['d', 'out', '-100.00', 'not_sent', 'João S.'],
      ['e', 'out', '-100.00', 'confirming', 'João S.'],
    ]);
    expect(filterRows(rows, 'in').map((r) => r.id)).toEqual(['c']);
    expect(filterRows(rows, 'out')).toHaveLength(4);
    expect(filterRows(rows, 'review').map((r) => r.id)).toEqual(['b']);
    expect(filterRows(rows, 'all')).toHaveLength(5);
    expect(heldPix(STATEMENT)?.operation_id).toBe('b');
    expect(heldPix({ ...STATEMENT, operations: [] })).toBeNull();
  });

  it('counts the Pix of the last 24 h once (a released hold is one Pix)', () => {
    expect(pixOutLast24hCents(STATEMENT, NOW)).toBe(360000);
    expect(pixOutLast24hCents({ ...STATEMENT, lines: [] }, NOW)).toBe(0);
  });

  it('protection: ok, basic, attention for another phone trusted in 7 days', () => {
    const devices = (boundAt: string, thisDevice = false): Devices => ({
      max_trusted: 2,
      trusted: [
        { binding_id: 'x', bound_at: boundAt, last_seen_at: boundAt, this_device: thisDevice },
      ],
      previous: [],
    });
    expect(protectionState({ location: true, rhythm: true, devices: null, now: NOW })).toBe('ok');
    expect(protectionState({ location: false, rhythm: true, devices: null, now: NOW })).toBe(
      'basic',
    );
    expect(protectionState({ location: true, rhythm: false, devices: null, now: NOW })).toBe(
      'basic',
    );
    expect(
      protectionState({
        location: true,
        rhythm: true,
        devices: devices('2026-12-20T12:00:00Z'),
        now: NOW,
      }),
    ).toBe('attention');
    expect(
      protectionState({
        location: true,
        rhythm: true,
        devices: devices('2026-12-20T12:00:00Z', true),
        now: NOW,
      }),
    ).toBe('ok');
    expect(
      protectionState({
        location: true,
        rhythm: true,
        devices: devices('2026-11-01T12:00:00Z'),
        now: NOW,
      }),
    ).toBe('ok');
  });
});

describe('money and time helpers', () => {
  it('cents both ways, never a float', () => {
    expect(toCents('1250.00')).toBe(125000);
    expect(toCents('0.5')).toBe(50);
    expect(toCents('-3.20')).toBe(-320);
    expect(fromCents(125000)).toBe('1250.00');
    expect(fromCents(-320)).toBe('-3.20');
    expect(fromCents(5)).toBe('0.05');
    expect(() => fromCents(0.5)).toThrow(InvalidMoneyError);
  });

  it('times and days', () => {
    expect(formatTime('2026-12-23T14:52:00', 'pt-BR')).toBe('14:52');
    expect(formatTime('nope', 'pt-BR')).toBe('nope');
    expect(formatDateTime('2026-12-23T14:52:00', 'pt-BR')).toBe('23/12/2026, 14:52');
    const now = new Date(2026, 11, 23, 15).getTime();
    expect(dayOf(new Date(2026, 11, 23, 1).toISOString(), now)).toBe('today');
    expect(dayOf(new Date(2026, 11, 22, 23).toISOString(), now)).toBe('yesterday');
    expect(dayOf(new Date(2026, 11, 20).toISOString(), now)).toBe('other');
    expect(dayOf('nope', now)).toBe('other');
  });

  it('formatTime falls back without Intl', () => {
    const spy = jest.spyOn(Intl, 'DateTimeFormat').mockImplementation(() => {
      throw new Error('no Intl');
    });
    expect(formatTime(new Date(2026, 11, 23, 9, 5).getTime(), 'pt-BR')).toBe('09:05');
    spy.mockRestore();
  });
});
