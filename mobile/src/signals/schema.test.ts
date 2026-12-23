import type { AppSignalsV1 } from './appSignals';
import { InvalidSignalsError, sanitizeAppSignals, validateAppSignals } from './schema';

const NOW = Date.parse('2026-12-23T12:00:00Z');

const valid = (): Record<string, unknown> => ({
  schema_version: 'app-signals-v1',
  source: 'device',
  collected_at: '2026-12-23T12:00:00.000Z',
  typing: {
    field: 'password',
    sample_size: 3,
    interval_mean_ms: 200,
    interval_stdev_ms: 40,
    pasted: false,
  },
  touch: { tap_count: 4, interval_mean_ms: 300, interval_stdev_ms: 50 },
  geo: { geohash: '6gyf4', permission: 'granted' },
  network: { kind: 'wifi', wifi_hash: '0123456789abcdef' },
  device: {
    platform: 'android',
    os_major: 15,
    physical: true,
    rooted: false,
    app_version: '0.1.0',
  },
});

function set(path: string, value: unknown) {
  const out = valid();
  const [section, key] = path.split('.');
  if (key) (out[section!] as Record<string, unknown>)[key] = value;
  else out[section!] = value;
  return out;
}

function refusal(value: unknown, now?: number): InvalidSignalsError {
  try {
    validateAppSignals(value, now);
  } catch (error) {
    expect(error).toBeInstanceOf(InvalidSignalsError);
    return error as InvalidSignalsError;
  }
  throw new Error('expected a refusal');
}

describe('app-signals-v1 allowlist (mirror of the server model)', () => {
  it('accepts the full contract, a minimal envelope and nulls', () => {
    expect(() => validateAppSignals(valid(), NOW)).not.toThrow();
    expect(() =>
      validateAppSignals({
        schema_version: 'app-signals-v1',
        source: 'device',
        collected_at: '2026-12-23T09:00:00-03:00',
        typing: null,
        touch: null,
        geo: { permission: 'denied', geohash: null },
        network: { kind: 'cellular' },
        device: { platform: 'ios', os_major: 18, app_version: '1.20.300' },
      }),
    ).not.toThrow();
  });

  it.each([
    ['lat', -23.56],
    ['ssid', 'Casa'],
    ['keys', 'abc'],
    ['extra', {}],
    ['geo.lat', -23.56],
    ['geo.lon', -46.65],
    ['network.ssid', 'Casa'],
    ['network.bssid', 'aa:bb'],
    ['typing.keys', '2468'],
    ['typing.text', '2468'],
    ['touch.x', 10],
    ['device.model', 'Pixel'],
  ])('refuses the unknown key %s, without echoing its value', (path, value) => {
    const error = refusal(set(path, value));
    expect(error.path).toBe(path);
    expect(error.rule).toBe('not allowed');
    expect(error.message).not.toContain(String(value));
  });

  it.each([
    ['typing.sample_size', 1],
    ['typing.sample_size', 257],
    ['typing.sample_size', 3.5],
    ['typing.interval_mean_ms', -1],
    ['typing.interval_mean_ms', 5001],
    ['typing.interval_stdev_ms', 5001],
    ['typing.field', 'cpf'],
    ['typing.pasted', 'false'],
    ['touch.tap_count', 1001],
    ['touch.tap_count', -1],
    ['touch.interval_mean_ms', 10001],
    ['touch.interval_stdev_ms', 10001],
    ['geo.permission', 'maybe'],
    ['geo.geohash', '6gyf'],
    ['geo.geohash', '6gyf40'],
    ['geo.geohash', '6gyfa'],
    ['geo.geohash', 12345],
    ['network.kind', 'ethernet'],
    ['network.wifi_hash', '0123456789ABCDEF'],
    ['network.wifi_hash', '0123456789abcde'],
    ['device.platform', 'web'],
    ['device.os_major', 6],
    ['device.os_major', 100],
    ['device.os_major', '15'],
    ['device.physical', 'yes'],
    ['device.rooted', 1],
    ['device.app_version', '1.2'],
    ['device.app_version', '01.2.3'],
    ['device.app_version', '1.2.3-beta'],
    ['typing', 'x'],
    ['schema_version', 'app-signals-v2'],
    ['source', 'server'],
    ['scenario', 'heist'],
    ['collected_at', '2026-12-23T12:00:00'],
    ['collected_at', 'yesterday'],
    ['collected_at', '2026-13-45T99:99:00Z'],
  ])('refuses %s = %j (same ranges as the server)', (path, value) => {
    expect(refusal(set(path, value)).path).toBe(path);
  });

  it('applies the cross-field rules', () => {
    expect(refusal(set('geo', { geohash: '6gyf4', permission: 'denied' })).path).toBe(
      'geo.geohash',
    );
    expect(refusal(set('network', { kind: 'cellular', wifi_hash: '0123456789abcdef' })).path).toBe(
      'network.wifi_hash',
    );
    expect(
      refusal(set('device', { platform: 'ios', os_major: 18, rooted: false, app_version: '1.0.0' }))
        .path,
    ).toBe('device.rooted');
    expect(refusal(set('scenario', 'travel')).path).toBe('scenario');
    expect(refusal({ ...valid(), source: 'scenario' }).path).toBe('scenario');
    expect(() =>
      validateAppSignals({ ...valid(), source: 'scenario', scenario: 'travel' }),
    ).not.toThrow();
  });

  it('checks freshness: at most 5 min old and 30 s ahead', () => {
    const at = (iso: string) => ({ ...valid(), collected_at: iso });
    expect(() => validateAppSignals(at('2026-12-23T11:55:00Z'), NOW)).not.toThrow();
    expect(refusal(at('2026-12-23T11:54:59Z'), NOW).rule).toBe('not fresh');
    expect(() => validateAppSignals(at('2026-12-23T12:00:30Z'), NOW)).not.toThrow();
    expect(refusal(at('2026-12-23T12:00:31Z'), NOW).rule).toBe('not fresh');
  });

  it('refuses a non-object', () => {
    expect(refusal('x').path).toBe('<root>');
    expect(refusal(null).path).toBe('<root>');
    expect(refusal([]).path).toBe('<root>');
  });

  it('sanitize drops a bad section to null and keeps the rest', () => {
    const bad = set('touch.tap_count', 5000) as unknown as AppSignalsV1;
    const out = sanitizeAppSignals(bad, NOW)!;
    expect(out.touch).toBeNull();
    expect(out.typing).toEqual(valid().typing);
    expect(sanitizeAppSignals({ ...valid(), schema_version: 'x' } as never, NOW)).toBeNull();
    expect(
      sanitizeAppSignals({ ...valid(), collected_at: '2026-12-23T11:00:00Z' } as never, NOW),
    ).toBeNull();
  });
});
