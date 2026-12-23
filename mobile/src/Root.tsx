// One import per weight, so only these five font files ship in the bundle.
import { Inter_400Regular } from '@expo-google-fonts/inter/400Regular';
import { Inter_500Medium } from '@expo-google-fonts/inter/500Medium';
import { Inter_600SemiBold } from '@expo-google-fonts/inter/600SemiBold';
import { Inter_700Bold } from '@expo-google-fonts/inter/700Bold';
import { JetBrainsMono_500Medium } from '@expo-google-fonts/jetbrains-mono/500Medium';
import { useFonts } from 'expo-font';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { bankUrl, dashboardUrl, demoPanelFlag } from './config';
import { expoCrypto, expoSecureStore } from './device/expo';
import { AppServicesProvider, type AppServices } from './flow/AppServices';
import { bootstrap, type BootstrapDeps } from './flow/bootstrap';
import { PrefsProviders } from './flow/PrefsProviders';
import { I18nProvider } from './i18n/I18nProvider';
import { RootNavigator } from './navigation/RootNavigator';
import type { StartRoute } from './navigation/types';
import { SplashScreen } from './screens/SplashScreen';
import { expoSensors } from './signals/expoSensors';
import { ThemeProvider } from './theme';

const defaultDeps = (): BootstrapDeps => ({
  baseUrl: bankUrl(),
  store: expoSecureStore,
  crypto: expoCrypto,
  sensors: expoSensors,
  demoPanel: demoPanelFlag(),
  dashboardUrl: dashboardUrl(),
});

/** Fonts (bundled, never fetched), the device credential and demo status, then the app. */
export function Root({ deps = defaultDeps }: { deps?: () => BootstrapDeps }) {
  const [fontsLoaded, fontError] = useFonts({
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
    Inter_700Bold,
    JetBrainsMono_500Medium,
  });
  const [services, setServices] = useState<AppServices | null>(null);
  const [failed, setFailed] = useState(false);
  // A restart (demo new_device, reset) builds the services again from the secure store.
  const [boot, setBoot] = useState<{ round: number; startAt?: StartRoute }>({ round: 0 });

  useEffect(() => {
    let alive = true;
    const restart = (startAt?: StartRoute) => {
      setServices(null);
      setBoot((b) => ({ round: b.round + 1, startAt }));
    };
    bootstrap(deps())
      .then((s) => alive && setServices({ ...s, startAt: boot.startAt, restart }))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [deps, boot]);

  const ready = (fontsLoaded || fontError !== null) && services !== null;
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <I18nProvider>
          <StatusBar style="auto" />
          {ready && services ? (
            <AppServicesProvider key={boot.round} value={services}>
              <PrefsProviders>
                <RootNavigator />
              </PrefsProviders>
            </AppServicesProvider>
          ) : (
            <SplashScreen failed={failed} />
          )}
        </I18nProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
