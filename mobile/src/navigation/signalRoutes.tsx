/**
 * Routes of the consent and permission screens (ONB-02, ONB-11, ONB-12) and SEC-40.
 */
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useState } from 'react';
import { Linking, Platform } from 'react-native';

import { useServices } from '../flow/AppServices';
import { LocationPermissionScreen, type LocationAsk } from '../screens/LocationPermissionScreen';
import { PrivacyScreen } from '../screens/PrivacyScreen';
import { RhythmScreen } from '../screens/RhythmScreen';
import { SignalsScreen } from '../screens/SignalsScreen';
import type { AppSignalsV1 } from '../signals/appSignals';
import { useSignalSettings } from '../signals/SignalsContext';
import type { PermissionState } from '../signals/sensors';
import { afterLoginRoute } from './afterLogin';
import type { RootStackParamList } from './types';

type Props<K extends keyof RootStackParamList> = NativeStackScreenProps<RootStackParamList, K>;

async function safely<T>(run: () => Promise<T>): Promise<T | null> {
  try {
    return await run();
  } catch {
    return null;
  }
}

export function PrivacyRoute({ navigation }: Props<'Privacy'>) {
  const { signals, account, startAt } = useServices();
  return (
    <PrivacyScreen
      onAccept={async () => {
        await signals.settings.acceptConsent();
        // Nothing before the consent counts (ADR-0052 §7).
        signals.touch.reset();
        const start = startAt ?? (account ? 'Password' : 'Welcome');
        navigation.reset({
          index: 0,
          routes: [
            start === 'Password' ? { name: start, params: { mode: 'unlock' } } : { name: start },
          ],
        });
      }}
      onOpenNotice={() => navigation.navigate('ComingSoon')}
      onOpenTerms={() => navigation.navigate('ComingSoon')}
    />
  );
}

export function PermissionLocationRoute({ navigation }: Props<'PermissionLocation'>) {
  const { signals } = useServices();
  const [state, setState] = useState<LocationAsk>('idle');
  const next = async () => {
    await signals.settings.markExplained('location');
    navigation.reset({ index: 0, routes: [{ name: afterLoginRoute(signals.settings) }] });
  };
  return (
    <LocationPermissionScreen
      state={state}
      onAllow={async () => {
        setState('asking');
        const answer = await safely(() => signals.sensors.location.request());
        // Asked once here; "don't ask again" or a no is never asked again in this flow.
        await signals.settings.markExplained('location');
        setState(answer?.status === 'granted' ? 'granted' : 'denied');
      }}
      onNotNow={() => void next()}
      onContinue={() => void next()}
    />
  );
}

export function PermissionRhythmRoute({ navigation }: Props<'PermissionRhythm'>) {
  const { signals } = useServices();
  const settings = useSignalSettings();
  return (
    <RhythmScreen
      enabled={settings?.prefs.rhythm ?? true}
      clock={signals.clock}
      onToggle={(on) => void signals.settings.setPref('rhythm', on)}
      onContinue={async () => {
        await signals.settings.markExplained('rhythm');
        signals.touch.reset();
        navigation.reset({ index: 0, routes: [{ name: 'Home' }] });
      }}
    />
  );
}

export function SignalsRoute({ navigation }: Props<'Signals'>) {
  const { signals } = useServices();
  const settings = useSignalSettings();
  const [location, setLocation] = useState<PermissionState | null>(null);
  const [lastSent, setLastSent] = useState<AppSignalsV1 | null>(signals.lastSent.current);
  const refresh = useCallback(
    () => safely(() => signals.sensors.location.permission()).then(setLocation),
    [signals],
  );
  useEffect(() => {
    safely(() => signals.sensors.location.permission()).then(setLocation);
    return signals.lastSent.subscribe(setLastSent);
  }, [signals]);
  if (!settings) return null;
  return (
    <SignalsScreen
      prefs={settings.prefs}
      location={location}
      platform={Platform.OS}
      lastSent={lastSent}
      onToggle={(name, on) => void signals.settings.setPref(name, on)}
      onAskLocation={async () => {
        await safely(() => signals.sensors.location.request());
        await refresh();
      }}
      onOpenSettings={() => void safely(() => Linking.openSettings())}
      onClose={() => navigation.goBack()}
    />
  );
}
