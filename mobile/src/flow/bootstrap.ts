import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import type { DemoStatus } from '../api/types';
import { ScenarioStore } from '../demo/scenarios';
import {
  loadAccount,
  loadOrCreateCredential,
  saveAccount,
  type RememberedAccount,
} from '../device/credential';
import type { CryptoPort, SecureStorePort } from '../device/ports';
import type { AppSignalsBuilder } from '../signals/appSignals';
import { DeviceSignalsBuilder } from '../signals/builder';
import { TypingRegistry } from '../signals/cadence';
import { LastSent } from '../signals/lastSent';
import { unavailableSensors, type SensorPorts } from '../signals/sensors';
import { SignalSettings } from '../signals/settings';
import { TouchRecorder } from '../signals/touch';
import type { AppServices } from './AppServices';
import { AuthFlow } from './authFlow';
import { PixFlow } from './pixFlow';
import { AppPrefs } from './prefs';

export interface BootstrapDeps {
  baseUrl: string;
  store: SecureStorePort;
  crypto: CryptoPort;
  fetchImpl?: typeof fetch;
  /** Replaces the sensor-backed builder (tests that need no signals). */
  signals?: AppSignalsBuilder;
  /** The phone's sensors; without them every section degrades to null. */
  sensors?: SensorPorts;
  clock?: () => number;
  /** The demo panel build flag (EXPO_PUBLIC_DEMO_PANEL); on by default. */
  demoPanel?: boolean;
  dashboardUrl?: string;
}

/**
 * First launch creates the device credential; every launch loads it, the signal settings and
 * the demo scenario, and asks the bank for demo mode.
 */
export async function bootstrap(deps: BootstrapDeps): Promise<AppServices> {
  const clock = deps.clock ?? Date.now;
  const uuid = () => deps.crypto.randomUUID();
  const credential = await loadOrCreateCredential(deps.store, deps.crypto);
  const account: RememberedAccount | null = await loadAccount(deps.store);
  const settings = await SignalSettings.load(deps.store);
  const prefs = await AppPrefs.load(deps.store);
  const scenarios = await ScenarioStore.load(deps.store, (n) => deps.crypto.randomBytes(n));
  const client = new BankClient({
    baseUrl: deps.baseUrl,
    session: new SessionManager(deps.clock),
    fetchImpl: deps.fetchImpl,
    maxAttempts: 2,
    clock,
  });

  let demo: DemoStatus | null = null;
  try {
    demo = await client.demo();
  } catch {
    demo = null; // offline or the bank is down: the picker shows its own state
  }
  const demoEnabled = demo?.demo === true && deps.demoPanel !== false;

  const sensors = deps.sensors ?? unavailableSensors;
  const typing = new TypingRegistry();
  const touch = new TouchRecorder();
  const lastSent = new LastSent();
  const builder = new DeviceSignalsBuilder({
    clock,
    crypto: deps.crypto,
    store: deps.store,
    sensors,
    settings,
    typing,
    touch,
    // A scenario is sent only while the bank is in demo mode (it refuses it otherwise).
    scenario: () => (demoEnabled ? scenarios.current : null),
    lastSent,
    serverOffsetMs: () => client.serverOffsetMs,
  });

  const flow = new AuthFlow({
    client,
    credential,
    uuid,
    signals: deps.signals ?? builder,
    now: () => clock() + client.serverOffsetMs,
    onSession: (session) =>
      saveAccount(deps.store, { handle: session.handle, firstName: session.firstName }),
  });
  const pix = new PixFlow({
    client,
    uuid,
    signals: deps.signals ?? builder,
    now: () => clock() + client.serverOffsetMs,
  });
  return {
    client,
    flow,
    pix,
    prefs,
    store: deps.store,
    credential,
    demo,
    account,
    signals: { builder, typing, touch, settings, lastSent, sensors, clock },
    scenarios,
    demoEnabled,
    baseUrl: deps.baseUrl,
    dashboardUrl: deps.dashboardUrl ?? 'http://localhost:3000',
    uuid,
  };
}
