import {
  assertAllowedSignals,
  ForbiddenSignalError,
  noSignals,
  SCHEMA_VERSION,
} from './appSignals';

describe('app_signals', () => {
  it('5.5 sends none', async () => {
    await expect(noSignals.build('login')).resolves.toBeNull();
  });

  it('accepts the ADR-0052 shape', () => {
    expect(() =>
      assertAllowedSignals({
        schema_version: SCHEMA_VERSION,
        source: 'device',
        collected_at: '2026-12-23T12:00:00Z',
        typing: {
          field: 'password',
          sample_size: 3,
          interval_mean_ms: 200,
          interval_stdev_ms: 40,
          pasted: false,
        },
        touch: { tap_count: 4, interval_mean_ms: 300, interval_stdev_ms: 50 },
        geo: { geohash: null, permission: 'denied' },
        network: { kind: 'cellular', wifi_hash: null },
        device: {
          platform: 'ios',
          os_major: 18,
          physical: true,
          rooted: null,
          app_version: '0.1.0',
        },
      }),
    ).not.toThrow();
    expect(() => assertAllowedSignals(null)).not.toThrow();
  });

  it.each([
    [{ lat: -23.5 }, 'lat'],
    [{ geo: { permission: 'granted', lat: 1 } }, 'geo.lat'],
    [{ network: { kind: 'wifi', ssid: 'Home' } }, 'network.ssid'],
    [{ typing: { keys: 'abc' } }, 'typing.keys'],
    [{ extra: { x: 1 } }, 'extra'],
  ])('refuses %j at %s, without echoing the value', (signals, path) => {
    try {
      assertAllowedSignals(signals);
      throw new Error('expected a refusal');
    } catch (error) {
      expect(error).toBeInstanceOf(ForbiddenSignalError);
      expect((error as ForbiddenSignalError).path).toBe(path);
      expect((error as Error).message).not.toMatch(/Home|abc|-23/);
    }
  });

  it('refuses a non-object', () => {
    expect(() => assertAllowedSignals('x')).toThrow(ForbiddenSignalError);
  });
});
