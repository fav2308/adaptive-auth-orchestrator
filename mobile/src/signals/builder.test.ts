import { base64UrlDecode, toHex } from '../device/encoding';
import { ScenarioStore, type ActiveScenario } from '../demo/scenarios';
import { MemoryStore, nodeCrypto, seedOnboarded } from '../test/fakes';
import { fakeSensors, RAW_FIX, RAW_SSID } from '../test/sensors';
import { DeviceSignalsBuilder, osMajor, plainSemver } from './builder';
import { CadenceRecorder, TypingRegistry } from './cadence';
import { LastSent } from './lastSent';
import { validateAppSignals } from './schema';
import { SIGNAL_KEYS, SignalSettings } from './settings';
import { TouchRecorder } from './touch';

const NOW = Date.parse('2026-12-23T12:00:00Z');

async function setup(
  sensorOverrides: Parameters<typeof fakeSensors>[0] = {},
  scenario: ActiveScenario | null = null,
  { onboarded = true, offset = 0 }: { onboarded?: boolean; offset?: number } = {},
) {
  const store = new MemoryStore();
  if (onboarded) await seedOnboarded(store); // consent given, ONB-11 and ONB-12 shown
  const settings = await SignalSettings.load(store);
  const typing = new TypingRegistry();
  const touch = new TouchRecorder();
  const lastSent = new LastSent();
  const sensors = fakeSensors(sensorOverrides);
  let current = scenario;
  const builder = new DeviceSignalsBuilder({
    clock: () => NOW,
    crypto: nodeCrypto,
    store,
    sensors: sensors.ports,
    settings,
    typing,
    touch,
    scenario: () => current,
    lastSent,
    serverOffsetMs: () => offset,
  });
  const typePin = () => {
    const r = new CadenceRecorder();
    [0, 180, 400, 590].forEach((at, i) => r.change(i, i + 1, NOW - 1000 + at));
    typing.commit(r.snapshot('password'), NOW - 400);
  };
  return {
    store,
    settings,
    typing,
    touch,
    lastSent,
    sensors,
    builder,
    typePin,
    setScenario: (s: ActiveScenario | null) => (current = s),
  };
}

describe('DeviceSignalsBuilder', () => {
  it('builds every section from the sensors, valid and fresh', async () => {
    const s = await setup();
    s.typePin();
    s.touch.tap(NOW - 900);
    s.touch.tap(NOW - 500);
    const out = (await s.builder.build('login'))!;
    expect(() => validateAppSignals(out, NOW)).not.toThrow();
    expect(out).toMatchObject({
      schema_version: 'app-signals-v1',
      source: 'device',
      collected_at: '2026-12-23T12:00:00.000Z',
      typing: { field: 'password', sample_size: 3, pasted: false },
      touch: { tap_count: 2, interval_mean_ms: 400, interval_stdev_ms: 0 },
      network: { kind: 'wifi' },
      device: {
        platform: 'android',
        os_major: 15,
        physical: true,
        rooted: false,
        app_version: '0.1.0',
      },
    });
    expect(out.geo).toEqual({ geohash: '6gycf', permission: 'granted' });
    expect(out.network!.wifi_hash).toMatch(/^[0-9a-f]{16}$/);
    expect('scenario' in out).toBe(false);
    expect(s.lastSent.current).toEqual(out);
  });

  it('never lets a raw reading or the salt out', async () => {
    const s = await setup();
    s.typePin();
    const json = JSON.stringify(await s.builder.build('login'));
    const salt = base64UrlDecode((await s.store.get(SIGNAL_KEYS.wifiSalt))!);
    for (const raw of [
      String(RAW_FIX.latitude),
      String(RAW_FIX.longitude),
      '-23.56',
      '-46.65',
      RAW_SSID,
      'Casa',
      toHex(salt),
      (await s.store.get(SIGNAL_KEYS.wifiSalt))!,
    ]) {
      expect(json).not.toContain(raw);
    }
    expect(json).not.toMatch(/"(lat|lon|latitude|longitude|ssid|bssid|keys|text)"/);
  });

  it('before ONB-02/11/12: no rhythm, no location fix, no Wi-Fi hash (ADR-0052 §7)', async () => {
    const s = await setup({}, null, { onboarded: false });
    s.typePin();
    s.touch.tap(NOW - 200);
    s.touch.tap(NOW - 100);
    const out = (await s.builder.build('login'))!;
    expect(out.typing).toBeNull();
    expect(out.touch).toBeNull();
    expect(out.geo).toEqual({ geohash: null, permission: 'unavailable' });
    expect(out.network).toEqual({ kind: 'wifi', wifi_hash: null });
    expect(s.sensors.calls.fix).toBe(0);
    expect(await s.store.get(SIGNAL_KEYS.wifiSalt)).toBeNull();
    // Consent alone is not enough for the rhythm: ONB-12 must have been shown.
    await s.settings.acceptConsent();
    await s.settings.markExplained('location');
    s.typePin();
    expect((await s.builder.build('login'))!.typing).toBeNull();
    await s.settings.markExplained('rhythm');
    s.typePin();
    expect((await s.builder.build('login'))!.typing).not.toBeNull();
  });

  it('stamps collected_at on the bank clock when the phone clock is off', async () => {
    const s = await setup({}, null, { offset: -90_000 });
    const out = (await s.builder.build('login'))!;
    expect(out.collected_at).toBe('2026-12-23T11:58:30.000Z');
  });

  it('a scenario override (the burst) tags the event whatever is active', async () => {
    const s = await setup({}, null);
    expect((await s.builder.build('pix', { id: 'pix_burst' }))!).toMatchObject({
      source: 'scenario',
      scenario: 'pix_burst',
    });
  });

  it('the Wi-Fi salt is created once per install and reused', async () => {
    const s = await setup();
    const a = (await s.builder.build('login'))!.network!.wifi_hash;
    const saved = await s.store.get(SIGNAL_KEYS.wifiSalt);
    const b = (await s.builder.build('login'))!.network!.wifi_hash;
    expect(a).toBe(b);
    expect(await s.store.get(SIGNAL_KEYS.wifiSalt)).toBe(saved);
  });

  it('typing only on its own field, per flow', async () => {
    const s = await setup();
    s.typePin();
    expect((await s.builder.build('binding'))!.typing!.field).toBe('password');
    expect((await s.builder.build('onboarding'))!.typing).toBeNull();
    expect((await s.builder.build('credit'))!.typing).toBeNull();
    expect((await s.builder.build('pix'))!.typing).toBeNull();
  });

  it('the touch window ends with each decision', async () => {
    const s = await setup();
    s.touch.tap(NOW - 200);
    s.touch.tap(NOW - 100);
    expect((await s.builder.build('login'))!.touch).not.toBeNull();
    expect((await s.builder.build('login'))!.touch).toBeNull();
  });

  it('the rhythm switch off sends typing and touch as null', async () => {
    const s = await setup();
    s.typePin();
    s.touch.tap(NOW - 200);
    s.touch.tap(NOW - 100);
    await s.settings.setPref('rhythm', false);
    const out = (await s.builder.build('login'))!;
    expect(out.typing).toBeNull();
    expect(out.touch).toBeNull();
  });

  it.each([
    [
      { permission: { status: 'denied', canAskAgain: false } },
      { geohash: null, permission: 'denied' },
    ],
    [
      { permission: { status: 'undetermined', canAskAgain: true } },
      { geohash: null, permission: 'unavailable' },
    ],
    [{ services: false }, { geohash: null, permission: 'unavailable' }],
    [{ fix: null }, { geohash: null, permission: 'granted' }],
    [{ fix: new Error('timeout') }, { geohash: null, permission: 'granted' }],
  ] as const)('location %j -> geo %j (never a blocker)', async (overrides, geo) => {
    const s = await setup(overrides as never);
    const out = (await s.builder.build('login'))!;
    expect(out.geo).toEqual(geo);
    expect(out.device).not.toBeNull();
  });

  it('the location switch off sends geo as null and takes no fix', async () => {
    const s = await setup();
    await s.settings.setPref('geo', false);
    expect((await s.builder.build('login'))!.geo).toBeNull();
    expect(s.sensors.calls.fix).toBe(0);
  });

  it.each([
    [{ network: { kind: 'wifi', ssid: null } }, { kind: 'wifi', wifi_hash: null }],
    [{ network: { kind: 'wifi', ssid: '' } }, { kind: 'wifi', wifi_hash: null }],
    [{ network: { kind: 'cellular', ssid: null } }, { kind: 'cellular', wifi_hash: null }],
    [{ network: { kind: 'offline', ssid: null } }, { kind: 'offline', wifi_hash: null }],
    [{ network: new Error('netinfo') }, null],
  ] as const)('network %j -> %j', async (overrides, network) => {
    const s = await setup(overrides as never);
    expect((await s.builder.build('login'))!.network).toEqual(network);
  });

  it('the Wi-Fi switch off keeps the kind and drops the hash', async () => {
    const s = await setup();
    await s.settings.setPref('wifi', false);
    expect((await s.builder.build('login'))!.network).toEqual({ kind: 'wifi', wifi_hash: null });
    expect(await s.store.get(SIGNAL_KEYS.wifiSalt)).toBeNull();
  });

  it('a salt that cannot be stored degrades the hash only', async () => {
    const s = await setup();
    jest.spyOn(s.store, 'set').mockRejectedValueOnce(new Error('keychain'));
    expect((await s.builder.build('login'))!.network).toEqual({ kind: 'wifi', wifi_hash: null });
    expect((await s.builder.build('login'))!.network!.wifi_hash).toMatch(/^[0-9a-f]{16}$/);
  });

  it.each([
    [
      { platform: 'ios', osVersion: '18.2.1', isDevice: false, rooted: true, appVersion: '0.1.0' },
      { platform: 'ios', os_major: 18, physical: false, rooted: null, app_version: '0.1.0' },
    ],
    [
      {
        platform: 'android',
        osVersion: '14',
        isDevice: null,
        rooted: null,
        appVersion: 'v1.02.3-rc1',
      },
      { platform: 'android', os_major: 14, physical: null, rooted: null, app_version: '1.2.3' },
    ],
    [{ platform: 'web', osVersion: '1', isDevice: true, rooted: null, appVersion: '1.0.0' }, null],
    [{ platform: 'ios', osVersion: null, isDevice: true, rooted: null, appVersion: '1.0.0' }, null],
    [{ platform: 'ios', osVersion: '18', isDevice: true, rooted: null, appVersion: 'dev' }, null],
    [
      { platform: 'android', osVersion: '6', isDevice: true, rooted: null, appVersion: '1.0.0' },
      null,
    ],
  ] as const)('device %j -> %j', async (device, expected) => {
    const s = await setup({ device: device as never });
    expect((await s.builder.build('login'))!.device).toEqual(expected);
  });

  it('a device sensor that throws degrades to null', async () => {
    const s = await setup({ device: new Error('expo-device') });
    expect((await s.builder.build('login'))!.device).toBeNull();
  });

  describe('demo scenarios (SYNTHETIC overrides, always tagged)', () => {
    it('travel sends a far cell and takes no fix', async () => {
      const s = await setup({}, { id: 'travel', cell: 'manaus' });
      const out = (await s.builder.build('login'))!;
      expect(out).toMatchObject({ source: 'scenario', scenario: 'travel' });
      expect(out.geo).toEqual({ geohash: '6xmq6', permission: 'granted' });
      expect(s.sensors.calls.fix).toBe(0);
    });

    it('travel works even with location denied', async () => {
      const s = await setup(
        { permission: { status: 'denied', canAskAgain: false } },
        { id: 'travel', cell: 'recife' },
      );
      expect((await s.builder.build('login'))!.geo!.geohash).toBe('7nx4n');
    });

    it('new_wifi sends its random hash, also without an SSID (iPhone)', async () => {
      const s = await setup(
        { network: { kind: 'cellular', ssid: null } },
        { id: 'new_wifi', wifiHash: 'aaaaaaaaaaaaaaaa' },
      );
      const out = (await s.builder.build('login'))!;
      expect(out.network).toEqual({ kind: 'wifi', wifi_hash: 'aaaaaaaaaaaaaaaa' });
      expect(out.scenario).toBe('new_wifi');
    });

    it.each(['sim_swap', 'pix_burst', 'new_device'] as const)(
      '%s overrides nothing and tags the event',
      async (id) => {
        const s = await setup({}, { id });
        const out = (await s.builder.build('pix'))!;
        expect(out).toMatchObject({ source: 'scenario', scenario: id });
        expect(out.geo!.geohash).toBe('6gycf');
      },
    );

    it('turning the scenario off goes back to source=device', async () => {
      const s = await setup({}, { id: 'sim_swap' });
      expect((await s.builder.build('login'))!.source).toBe('scenario');
      s.setScenario(null);
      const out = (await s.builder.build('login'))!;
      expect(out.source).toBe('device');
      expect('scenario' in out).toBe(false);
    });
  });

  it('the scenario store persists one scenario and makes a fresh Wi-Fi hash', async () => {
    const store = new MemoryStore();
    const scenarios = await ScenarioStore.load(store, nodeCrypto.randomBytes);
    const a = await scenarios.activate('new_wifi');
    expect(a.wifiHash).toMatch(/^[0-9a-f]{16}$/);
    const reloaded = await ScenarioStore.load(store, nodeCrypto.randomBytes);
    expect(reloaded.current).toEqual(a);
    expect((await scenarios.activate('new_wifi')).wifiHash).not.toBe(a.wifiHash);
  });
});

describe('device helpers', () => {
  it('reads the OS major and a plain X.Y.Z', () => {
    expect(osMajor('18.2.1')).toBe(18);
    expect(osMajor(' 15 ')).toBe(15);
    expect(osMajor(null)).toBeNull();
    expect(osMajor('beta')).toBeNull();
    expect(plainSemver('0.1.0')).toBe('0.1.0');
    expect(plainSemver('10.00.7+build')).toBe('10.0.7');
    expect(plainSemver('12345.0.0')).toBeNull();
    expect(plainSemver(null)).toBeNull();
  });
});
