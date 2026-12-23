/**
 * Ports for the phone's sensors. The Expo adapters (`expoSensors.ts`) read the OS; tests use
 * simulated implementations. A port may hand raw readings (a coordinate, an SSID) to the
 * builder, which derives the contract's values at once and drops the readings: they are never
 * returned, stored, logged or sent.
 */
export type OsPermission = 'granted' | 'denied' | 'undetermined';

export interface PermissionState {
  status: OsPermission;
  /** False after "don't ask again": the OS will not show its dialog any more. */
  canAskAgain: boolean;
}

export interface Coordinates {
  latitude: number;
  longitude: number;
}

export interface LocationPort {
  /** The OS permission, without asking. */
  permission(): Promise<PermissionState>;
  /** Shows the OS dialog (only after our own explainer, ONB-11). When-in-use only. */
  request(): Promise<PermissionState>;
  /** Location services on at all (a granted app with services off reads as unavailable). */
  servicesEnabled(): Promise<boolean>;
  /** One coarse fix for one action, or null. The caller encodes it and drops it. */
  fix(): Promise<Coordinates | null>;
}

export type NetworkKind = 'wifi' | 'cellular' | 'offline' | 'unknown';

export interface NetworkReading {
  kind: NetworkKind;
  /** The Wi-Fi name when the OS gives it (Android with location; never in Expo Go on iOS). */
  ssid: string | null;
}

export interface NetworkPort {
  read(): Promise<NetworkReading>;
}

export interface DeviceReading {
  platform: string;
  osVersion: string | null;
  isDevice: boolean | null;
  /** Android only; null on iOS or when the check fails. */
  rooted: boolean | null;
  appVersion: string | null;
}

export interface DevicePort {
  read(): Promise<DeviceReading>;
}

export interface SensorPorts {
  location: LocationPort;
  network: NetworkPort;
  device: DevicePort;
}

/** No sensors at all (tests, or a platform without them): every section degrades. */
export const unavailableSensors: SensorPorts = {
  location: {
    permission: async () => ({ status: 'undetermined', canAskAgain: false }),
    request: async () => ({ status: 'undetermined', canAskAgain: false }),
    servicesEnabled: async () => false,
    fix: async () => null,
  },
  network: { read: async () => ({ kind: 'unknown', ssid: null }) },
  device: {
    read: async () => {
      throw new Error('no device sensor');
    },
  },
};
