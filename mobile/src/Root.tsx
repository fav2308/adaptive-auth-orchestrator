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

import { bankUrl } from './config';
import { expoCrypto, expoSecureStore } from './device/expo';
import { AppServicesProvider, type AppServices } from './flow/AppServices';
import { bootstrap, type BootstrapDeps } from './flow/bootstrap';
import { I18nProvider } from './i18n/I18nProvider';
import { RootNavigator } from './navigation/RootNavigator';
import { SplashScreen } from './screens/SplashScreen';
import { ThemeProvider } from './theme';

const defaultDeps = (): BootstrapDeps => ({
  baseUrl: bankUrl(),
  store: expoSecureStore,
  crypto: expoCrypto,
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

  useEffect(() => {
    let alive = true;
    bootstrap(deps())
      .then((s) => alive && setServices(s))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [deps]);

  const ready = (fontsLoaded || fontError !== null) && services !== null;
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <I18nProvider>
          <StatusBar style="auto" />
          {ready && services ? (
            <AppServicesProvider value={services}>
              <RootNavigator />
            </AppServicesProvider>
          ) : (
            <SplashScreen failed={failed} />
          )}
        </I18nProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
