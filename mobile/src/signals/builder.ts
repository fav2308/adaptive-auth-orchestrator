/**
 * Builds `app-signals-v1` for one user action (ADR-0052 §2), from the phone's sensors or, while
 * a demo scenario is on, with its SYNTHETIC overrides.
 *
 * - Every section is optional: a sensor that fails, times out or is switched off is `null`
 *   (unknown), never a failure of the action (ADR-0052 §5).
 * - Raw readings stay inside this function: the coordinates become a 5-character geohash and
 *   the SSID an HMAC under the install salt, and both readings are dropped.
 * - The result is checked against the client mirror of the server's model before it is
 *   returned; a section that would break it is dropped, and an invalid envelope sends nothing.
 * - Built once per action, so a retry with the same Idempotency-Key resends the same body.
 */
import type { CryptoPort, SecureStorePort } from '../device/ports';
import {
  SCHEMA_VERSION,
  type AppSignalsBuilder,
  type AppSignalsV1,
  type DeviceSignals,
  type GeoSignals,
  type NetworkSignals,
  type SignalFlow,
} from './appSignals';
import type { TypedField, TypingRegistry } from './cadence';
import { encodeGeohash } from './geohash';
import { wifiHash } from './hmac';
import type { LastSent } from './lastSent';
import { sanitizeAppSignals, SEMVER } from './schema';
import type { SensorPorts } from './sensors';
import { loadOrCreateSalt, type SignalSettings } from './settings';
import type { TouchRecorder } from './touch';
import { farCell, type ActiveScenario } from '../demo/scenarios';

export interface SignalsBuilderDeps {
  clock: () => number;
  crypto: CryptoPort;
  store: SecureStorePort;
  sensors: SensorPorts;
  settings: SignalSettings;
  typing: TypingRegistry;
  touch: TouchRecorder;
  /** The active scenario, already gated on demo mode (null outside demo mode). */
  scenario: () => ActiveScenario | null;
  lastSent: LastSent;
  /** How far the bank's clock is ahead of the phone's (from its `Date` header). */
  serverOffsetMs?: () => number;
}

/** Which typed field rides on which decision (typing is measured only on these two inputs). */
const TYPED: Record<SignalFlow, TypedField | null> = {
  login: 'password',
  binding: 'password',
  onboarding: null,
  pix: 'pix_amount',
  credit: null,
};

async function safe<T>(read: () => Promise<T>): Promise<T | null> {
  try {
    return await read();
  } catch {
    return null;
  }
}

/** "18.2.1" -> 18; anything else -> null. */
export function osMajor(version: string | null): number | null {
  const match = /^(\d+)/.exec(version?.trim() ?? '');
  return match ? Number(match[1]) : null;
}

/** "1.2.3-beta" or "01.2.3" -> "1.2.3"; null when there is no X.Y.Z. */
export function plainSemver(version: string | null): string | null {
  const match = /^v?(\d+)\.(\d+)\.(\d+)/.exec(version?.trim() ?? '');
  if (!match) return null;
  const out = match
    .slice(1, 4)
    .map((part) => String(Number(part)))
    .join('.');
  return SEMVER.test(out) ? out : null;
}

export class DeviceSignalsBuilder implements AppSignalsBuilder {
  private salt: Promise<Uint8Array> | null = null;

  constructor(private readonly deps: SignalsBuilderDeps) {}

  async build(flow: SignalFlow, scenarioOverride?: ActiveScenario): Promise<AppSignalsV1 | null> {
    const { settings, clock } = this.deps;
    const scenario = scenarioOverride ?? this.deps.scenario();
    const [geo, network, device] = await Promise.all([
      safe(() => this.geo(scenario)),
      safe(() => this.network(scenario)),
      safe(() => this.device()),
    ]);
    const now = clock();
    // Measured only once ONB-12 was shown and while its switch is on (ADR-0052 §7).
    const rhythm = settings.rhythmActive();
    const field = TYPED[flow];
    const typing = rhythm && field ? this.deps.typing.latest(field, now) : null;
    const touch = rhythm ? this.deps.touch.snapshot(now) : null;
    // The touch window is the flow's screens up to this decision.
    this.deps.touch.reset();

    const candidate: AppSignalsV1 = {
      schema_version: SCHEMA_VERSION,
      source: scenario ? 'scenario' : 'device',
      ...(scenario ? { scenario: scenario.id } : {}),
      collected_at: new Date(now + this.offset()).toISOString(),
      typing,
      touch,
      geo,
      network,
      device,
    };
    const signals = sanitizeAppSignals(candidate, now + this.offset());
    if (signals) this.deps.lastSent.set(signals);
    return signals;
  }

  private offset(): number {
    return this.deps.serverOffsetMs?.() ?? 0;
  }

  private async geo(scenario: ActiveScenario | null): Promise<GeoSignals | null> {
    if (scenario?.id === 'travel') {
      // SYNTHETIC far cell: no reading is taken at all.
      return { geohash: farCell(scenario.cell).geohash, permission: 'granted' };
    }
    if (!this.deps.settings.prefs.geo) return null;
    // Nothing is read before ONB-11 explained it, even if the OS already granted location
    // (in Expo Go the grant can come from another project).
    if (!this.deps.settings.current.explained.location) {
      return { geohash: null, permission: 'unavailable' };
    }
    const { location } = this.deps.sensors;
    const permission = await location.permission();
    if (permission.status === 'denied') return { geohash: null, permission: 'denied' };
    if (permission.status !== 'granted') return { geohash: null, permission: 'unavailable' };
    if (!(await safe(() => location.servicesEnabled()))) {
      return { geohash: null, permission: 'unavailable' };
    }
    const fix = await safe(() => location.fix());
    const geohash = fix ? encodeGeohash(fix.latitude, fix.longitude) : null;
    return { geohash, permission: 'granted' };
  }

  private async network(scenario: ActiveScenario | null): Promise<NetworkSignals | null> {
    if (scenario?.id === 'new_wifi' && scenario.wifiHash) {
      // SYNTHETIC: a fresh random hash, also on iPhone where the real one is usually null.
      return { kind: 'wifi', wifi_hash: scenario.wifiHash };
    }
    const reading = await this.deps.sensors.network.read();
    if (reading.kind !== 'wifi') return { kind: reading.kind, wifi_hash: null };
    const ssid = reading.ssid?.length ? reading.ssid : null;
    // The Wi-Fi name is explained on ONB-11 too: no hash before it.
    const allowed = this.deps.settings.prefs.wifi && this.deps.settings.current.explained.location;
    if (!ssid || !allowed) return { kind: 'wifi', wifi_hash: null };
    const hash = await safe(async () => wifiHash(await this.installSalt(), ssid, this.deps.crypto));
    return { kind: 'wifi', wifi_hash: hash };
  }

  private installSalt(): Promise<Uint8Array> {
    if (!this.salt) {
      this.salt = loadOrCreateSalt(this.deps.store, (n) => this.deps.crypto.randomBytes(n));
      this.salt.catch(() => {
        this.salt = null;
      });
    }
    return this.salt;
  }

  private async device(): Promise<DeviceSignals | null> {
    const reading = await this.deps.sensors.device.read();
    if (reading.platform !== 'ios' && reading.platform !== 'android') return null;
    const os = osMajor(reading.osVersion);
    const version = plainSemver(reading.appVersion);
    if (os === null || version === null) return null;
    return {
      platform: reading.platform,
      os_major: os,
      physical: reading.isDevice,
      rooted: reading.platform === 'android' ? reading.rooted : null,
      app_version: version,
    };
  }
}
