import { appVersion, bankUrl, DEFAULT_BANK_URL } from './config';

describe('config', () => {
  it('defaults to the local bank', () => {
    expect(bankUrl({})).toBe(DEFAULT_BANK_URL);
    expect(bankUrl({ EXPO_PUBLIC_BANK_URL: '  ' })).toBe(DEFAULT_BANK_URL);
  });

  it('reads EXPO_PUBLIC_BANK_URL without a trailing slash', () => {
    expect(bankUrl({ EXPO_PUBLIC_BANK_URL: 'http://192.168.0.10:8100/' })).toBe(
      'http://192.168.0.10:8100',
    );
  });

  it('has an app version', () => {
    expect(appVersion()).toMatch(/^\d+\.\d+\.\d+$/);
  });
});
