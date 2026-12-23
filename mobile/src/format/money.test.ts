import { formatShortDate } from './date';
import { formatBRL, HIDDEN_MONEY, InvalidMoneyError, parseMoney } from './money';

describe('money', () => {
  it.each([
    ['12500.00', 'R$\u00A012.500,00', 'R$12,500.00'],
    ['3200.50', 'R$\u00A03.200,50', 'R$3,200.50'],
    ['750', 'R$\u00A0750,00', 'R$750.00'],
    ['0.5', 'R$\u00A00,50', 'R$0.50'],
    ['1234567.89', 'R$\u00A01.234.567,89', 'R$1,234,567.89'],
    ['-150.00', '-R$\u00A0150,00', '-R$150.00'],
    ['-0.00', 'R$\u00A00,00', 'R$0.00'],
    ['0001.10', 'R$\u00A01,10', 'R$1.10'],
  ])('%s formats as %j / %j', (value, pt, en) => {
    expect(formatBRL(value, 'pt-BR')).toBe(pt);
    expect(formatBRL(value, 'en-US')).toBe(en);
  });

  it('matches Intl for BRL', () => {
    const intl = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
    expect(formatBRL('48000.00', 'pt-BR')).toBe(intl.format(48000));
    const intlEn = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'BRL' });
    expect(formatBRL('48000.00', 'en-US')).toBe(intlEn.format(48000));
  });

  it('never goes through a float', () => {
    // 0.1 + 0.2 style errors cannot happen: the digits are kept as text.
    expect(parseMoney('90071992547409.93')).toEqual({
      negative: false,
      units: '90071992547409',
      cents: '93',
    });
  });

  it.each(['', 'abc', '1,50', '1.234', '1e3', '12.'])('refuses %j', (value) => {
    expect(() => formatBRL(value, 'pt-BR')).toThrow(InvalidMoneyError);
  });

  it('hidden money', () => {
    expect(HIDDEN_MONEY).toBe('R$\u00A0••••');
  });
});

describe('dates', () => {
  it('short date per locale', () => {
    expect(formatShortDate('2026-12-22T15:00:00Z', 'pt-BR')).toBe('22/12/2026');
    expect(formatShortDate('2026-12-22T15:00:00Z', 'en-US')).toBe('12/22/2026');
  });

  it('keeps an unparseable value as is', () => {
    expect(formatShortDate('soon', 'pt-BR')).toBe('soon');
  });
});
