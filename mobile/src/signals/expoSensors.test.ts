import NetInfo from '@react-native-community/netinfo';
import * as Device from 'expo-device';
import * as Location from 'expo-location';
import { Platform } from 'react-native';

import { expoSensors, FIX_TIMEOUT_MS } from './expoSensors';

const loc = Location as jest.Mocked<typeof Location>;
const net = NetInfo as jest.Mocked<typeof NetInfo>;

describe('Expo sensor adapters', () => {
  afterEach(() => {
    jest.useRealTimers();
    jest.clearAllMocks();
  });

  it('maps the OS permission', async () => {
    loc.getForegroundPermissionsAsync.mockResolvedValueOnce({
      status: 'granted',
      canAskAgain: true,
    } as never);
    expect(await expoSensors.location.permission()).toEqual({
      status: 'granted',
      canAskAgain: true,
    });
    loc.requestForegroundPermissionsAsync.mockResolvedValueOnce({
      status: 'denied',
      canAskAgain: false,
    } as never);
    expect(await expoSensors.location.request()).toEqual({ status: 'denied', canAskAgain: false });
    loc.getForegroundPermissionsAsync.mockResolvedValueOnce({
      status: 'undetermined',
      canAskAgain: true,
    } as never);
    expect((await expoSensors.location.permission()).status).toBe('undetermined');
    loc.hasServicesEnabledAsync.mockResolvedValueOnce(true);
    expect(await expoSensors.location.servicesEnabled()).toBe(true);
  });

  it('takes a recent last-known fix first, else one coarse fix', async () => {
    loc.getLastKnownPositionAsync.mockResolvedValueOnce({
      coords: { latitude: 1, longitude: 2 },
    } as never);
    expect(await expoSensors.location.fix()).toEqual({ latitude: 1, longitude: 2 });
    expect(loc.getCurrentPositionAsync).not.toHaveBeenCalled();

    loc.getLastKnownPositionAsync.mockRejectedValueOnce(new Error('none'));
    loc.getCurrentPositionAsync.mockResolvedValueOnce({
      coords: { latitude: 3, longitude: 4 },
    } as never);
    expect(await expoSensors.location.fix()).toEqual({ latitude: 3, longitude: 4 });
    expect(loc.getCurrentPositionAsync).toHaveBeenCalledWith({ accuracy: Location.Accuracy.Low });

    loc.getLastKnownPositionAsync.mockResolvedValueOnce(null);
    loc.getCurrentPositionAsync.mockRejectedValueOnce(new Error('off'));
    expect(await expoSensors.location.fix()).toBeNull();
  });

  it('gives up on a fix after the timeout', async () => {
    jest.useFakeTimers();
    loc.getLastKnownPositionAsync.mockResolvedValueOnce(null);
    loc.getCurrentPositionAsync.mockReturnValueOnce(new Promise(() => undefined));
    const fix = expoSensors.location.fix();
    await jest.advanceTimersByTimeAsync(FIX_TIMEOUT_MS);
    expect(await fix).toBeNull();
  });

  it.each([
    [
      { isConnected: false, type: 'wifi' },
      { kind: 'offline', ssid: null },
    ],
    [
      { isConnected: true, type: 'none' },
      { kind: 'offline', ssid: null },
    ],
    [
      { isConnected: true, type: 'wifi', details: { ssid: 'Casa' } },
      { kind: 'wifi', ssid: 'Casa' },
    ],
    [
      { isConnected: true, type: 'wifi', details: { ssid: '<unknown ssid>' } },
      { kind: 'wifi', ssid: null },
    ],
    [
      { isConnected: true, type: 'wifi', details: null },
      { kind: 'wifi', ssid: null },
    ],
    [
      { isConnected: true, type: 'cellular' },
      { kind: 'cellular', ssid: null },
    ],
    [
      { isConnected: null, type: 'other' },
      { kind: 'unknown', ssid: null },
    ],
  ])('NetInfo %j -> %j', async (state, reading) => {
    net.fetch.mockResolvedValueOnce(state as never);
    expect(await expoSensors.network.read()).toEqual(reading);
  });

  it('asks NetInfo for the SSID once', async () => {
    await jest.isolateModulesAsync(async () => {
      const fresh = jest.requireActual<typeof import('./expoSensors')>('./expoSensors');
      const info = jest.requireMock<{ default: jest.Mocked<typeof NetInfo> }>(
        '@react-native-community/netinfo',
      ).default;
      info.fetch.mockResolvedValue({ isConnected: true, type: 'cellular' } as never);
      await fresh.expoSensors.network.read();
      await fresh.expoSensors.network.read();
      expect(info.configure).toHaveBeenCalledTimes(1);
      expect(info.configure).toHaveBeenCalledWith({ shouldFetchWiFiSSID: true });
    });
  });

  it('reads the device: root check only on Android', async () => {
    const ios = await expoSensors.device.read();
    expect(ios).toEqual({
      platform: Platform.OS,
      osVersion: '18.2',
      isDevice: true,
      rooted: Platform.OS === 'android' ? false : null,
      appVersion: expect.stringMatching(/^\d+\.\d+\.\d+$/),
    });
    const original = Platform.OS;
    Object.defineProperty(Platform, 'OS', { value: 'android', configurable: true });
    (Device.isRootedExperimentalAsync as jest.Mock).mockRejectedValueOnce(new Error('x'));
    expect((await expoSensors.device.read()).rooted).toBeNull();
    (Device.isRootedExperimentalAsync as jest.Mock).mockResolvedValueOnce(true);
    expect((await expoSensors.device.read()).rooted).toBe(true);
    Object.defineProperty(Platform, 'OS', { value: original, configurable: true });
  });
});
