/**
 * Simulated sensors: they hand the builder RAW readings (a precise coordinate, an SSID), as the
 * OS does, so tests can prove those readings never leave the phone.
 */
import type {
  Coordinates,
  DeviceReading,
  NetworkReading,
  PermissionState,
  SensorPorts,
} from '../signals/sensors';

/** A synthetic precise fix (Av. Paulista area) and a synthetic home network name. */
export const RAW_FIX: Coordinates = { latitude: -23.561684, longitude: -46.655981 };
export const RAW_SSID = 'Casa-Marina-5G';

export interface FakeSensorState {
  permission: PermissionState;
  requestAnswer: PermissionState;
  services: boolean;
  fix: Coordinates | null | Error;
  network: NetworkReading | Error;
  device: DeviceReading | Error;
}

export function fakeSensors(overrides: Partial<FakeSensorState> = {}) {
  const state: FakeSensorState = {
    permission: { status: 'granted', canAskAgain: true },
    requestAnswer: { status: 'granted', canAskAgain: true },
    services: true,
    fix: RAW_FIX,
    network: { kind: 'wifi', ssid: RAW_SSID },
    device: {
      platform: 'android',
      osVersion: '15',
      isDevice: true,
      rooted: false,
      appVersion: '0.1.0',
    },
    ...overrides,
  };
  const calls = { fix: 0, request: 0 };
  const value = <T>(v: T | Error): T => {
    if (v instanceof Error) throw v;
    return v;
  };
  const ports: SensorPorts = {
    location: {
      permission: async () => state.permission,
      request: async () => {
        calls.request += 1;
        state.permission = state.requestAnswer;
        return state.requestAnswer;
      },
      servicesEnabled: async () => state.services,
      fix: async () => {
        calls.fix += 1;
        return value(state.fix);
      },
    },
    network: { read: async () => value(state.network) },
    device: { read: async () => value(state.device) },
  };
  return { ports, state, calls };
}
