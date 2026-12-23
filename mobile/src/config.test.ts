import {
  appVersion,
  bankUrl,
  dashboardUrl,
  DEFAULT_BANK_URL,
  DEFAULT_DASHBOARD_URL,
  demoPanelFlag,
} from './config';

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

describe('more config', () => {
  it('reads the public env by literal name (what Expo inlines)', () => {
    const before = process.env.EXPO_PUBLIC_BANK_URL;
    process.env.EXPO_PUBLIC_BANK_URL = 'http://10.0.2.2:8100';
    expect(bankUrl()).toBe('http://10.0.2.2:8100');
    if (before === undefined) delete process.env.EXPO_PUBLIC_BANK_URL;
    else process.env.EXPO_PUBLIC_BANK_URL = before;
  });

  it('has a dashboard link and a demo flag', () => {
    expect(dashboardUrl({})).toBe(DEFAULT_DASHBOARD_URL);
    expect(dashboardUrl({ EXPO_PUBLIC_DASHBOARD_URL: 'http://192.168.0.10:3000/' })).toBe(
      'http://192.168.0.10:3000',
    );
    expect(demoPanelFlag({})).toBe(true);
    expect(demoPanelFlag({ EXPO_PUBLIC_DEMO_PANEL: '1' })).toBe(true);
    expect(demoPanelFlag({ EXPO_PUBLIC_DEMO_PANEL: '0' })).toBe(false);
  });
});
