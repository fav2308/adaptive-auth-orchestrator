/**
 * The Expo adapters of the sensor ports. Only modules that ship in Expo Go (SDK 58):
 * expo-location, @react-native-community/netinfo, expo-device, expo-application.
 *
 * Expo Go limits (mobile/README):
 * - iOS never gives the SSID to Expo Go (no Wi-Fi entitlement): `ssid` is always null there.
 * - Android gives the SSID only with location granted (Android 10+ wants precise location);
 *   it answers "<unknown ssid>" otherwise, read here as null.
 * - Root detection is Android-only and experimental; iOS is null.
 * - In Expo Go the native app version is Expo Go's, so the manifest version comes first.
 */
import NetInfo, { NetInfoStateType } from '@react-native-community/netinfo';
import * as Application from 'expo-application';
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Location from 'expo-location';
import { Platform } from 'react-native';

import type { NetworkReading, PermissionState, SensorPorts } from './sensors';

/** How long one action waits for a fix before sending `geohash: null`. */
export const FIX_TIMEOUT_MS = 3000;
/** A last known fix this recent is good enough (and instant). */
const LAST_KNOWN_MAX_AGE_MS = 2 * 60 * 1000;

function permission(response: Location.LocationPermissionResponse): PermissionState {
  const status =
    response.status === Location.PermissionStatus.GRANTED
      ? 'granted'
      : response.status === Location.PermissionStatus.DENIED
        ? 'denied'
        : 'undetermined';
  return { status, canAskAgain: response.canAskAgain };
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), ms);
    promise.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      () => {
        clearTimeout(timer);
        resolve(null);
      },
    );
  });
}

let ssidConfigured = false;

export const expoSensors: SensorPorts = {
  location: {
    permission: async () => permission(await Location.getForegroundPermissionsAsync()),
    request: async () => permission(await Location.requestForegroundPermissionsAsync()),
    servicesEnabled: () => Location.hasServicesEnabledAsync(),
    async fix() {
      const last = await Location.getLastKnownPositionAsync({
        maxAge: LAST_KNOWN_MAX_AGE_MS,
      }).catch(() => null);
      const reading =
        last ??
        (await withTimeout(
          Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Low }),
          FIX_TIMEOUT_MS,
        ));
      if (!reading) return null;
      return { latitude: reading.coords.latitude, longitude: reading.coords.longitude };
    },
  },
  network: {
    async read(): Promise<NetworkReading> {
      if (!ssidConfigured) {
        NetInfo.configure({ shouldFetchWiFiSSID: true });
        ssidConfigured = true;
      }
      const state = await NetInfo.fetch();
      if (state.isConnected === false || state.type === NetInfoStateType.none) {
        return { kind: 'offline', ssid: null };
      }
      if (state.type === NetInfoStateType.wifi) {
        const raw = state.details?.ssid ?? null;
        const ssid = raw && raw !== '<unknown ssid>' ? raw : null;
        return { kind: 'wifi', ssid };
      }
      if (state.type === NetInfoStateType.cellular) return { kind: 'cellular', ssid: null };
      return { kind: 'unknown', ssid: null };
    },
  },
  device: {
    async read() {
      const rooted =
        Platform.OS === 'android'
          ? await Device.isRootedExperimentalAsync().catch(() => null)
          : null;
      return {
        platform: Platform.OS,
        osVersion: Device.osVersion,
        isDevice: Device.isDevice,
        rooted,
        appVersion: Constants.expoConfig?.version ?? Application.nativeApplicationVersion,
      };
    },
  },
};
