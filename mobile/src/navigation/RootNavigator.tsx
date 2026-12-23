import {
  createNavigationContainerRef,
  DarkTheme,
  DefaultTheme,
  NavigationContainer,
} from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { useEffect, useMemo } from 'react';
import { AppState } from 'react-native';

import { useServices } from '../flow/AppServices';
import { useTheme } from '../theme';
import {
  BindingRoute,
  BoundRoute,
  ChallengeRoute,
  ComingSoonRoute,
  CustomerPickerRoute,
  DeniedRoute,
  HomeRoute,
  PasswordRoute,
  ReplaceDeviceRoute,
  ReviewRoute,
  UnavailableRoute,
  WelcomeRoute,
} from './routes';
import type { RootStackParamList } from './types';

const Stack = createNativeStackNavigator<RootStackParamList>();
export const navigationRef = createNavigationContainerRef<RootStackParamList>();

/** How often the idle timeout is checked while the app is open. */
const EXPIRY_CHECK_MS = 15_000;

/**
 * React Navigation's native stack (ADR in mobile/README): explicit, typed routes; no URL
 * linking, so no deep link can open a step of the login flow or carry its state.
 */
export function RootNavigator() {
  const { client, account, pending } = useServices();
  const theme = useTheme();

  // A session that ends (idle 10 min, 12 h lifetime, a 401) takes the person back to login.
  useEffect(() => {
    const session = client.session;
    const unsubscribe = session.subscribe((reason) => {
      if (reason === 'logout' || !navigationRef.isReady()) return;
      const known = pending.current;
      if (known) {
        pending.start(known);
        navigationRef.reset({
          index: 0,
          routes: [
            {
              name: 'Password',
              params:
                reason === 'unauthenticated'
                  ? { mode: 'unlock' }
                  : { mode: 'unlock', notice: 'idle' },
            },
          ],
        });
      } else {
        navigationRef.reset({ index: 0, routes: [{ name: 'Welcome' }] });
      }
    });
    const check = () => void session.current;
    const timer = setInterval(check, EXPIRY_CHECK_MS);
    const appState = AppState.addEventListener('change', (state) => {
      if (state === 'active') check();
    });
    return () => {
      unsubscribe();
      clearInterval(timer);
      appState.remove();
    };
  }, [client, pending]);

  const navTheme = useMemo(() => {
    const base = theme.name === 'dark' ? DarkTheme : DefaultTheme;
    return {
      ...base,
      colors: {
        ...base.colors,
        primary: theme.colors.accent,
        background: theme.colors.bg,
        card: theme.colors.surface,
        text: theme.colors.text,
        border: theme.colors.border,
      },
    };
  }, [theme]);

  return (
    <NavigationContainer ref={navigationRef} theme={navTheme}>
      <Stack.Navigator
        initialRouteName={account ? 'Password' : 'Welcome'}
        screenOptions={{ headerShown: false, animation: 'fade' }}
      >
        <Stack.Screen name="Welcome" component={WelcomeRoute} />
        <Stack.Screen name="ComingSoon" component={ComingSoonRoute} />
        <Stack.Screen name="CustomerPicker" component={CustomerPickerRoute} />
        <Stack.Screen
          name="Password"
          component={PasswordRoute}
          initialParams={{ mode: 'unlock' }}
        />
        <Stack.Screen name="Binding" component={BindingRoute} />
        <Stack.Screen name="ReplaceDevice" component={ReplaceDeviceRoute} />
        <Stack.Screen
          name="Challenge"
          component={ChallengeRoute}
          options={{ gestureEnabled: false }}
        />
        <Stack.Screen name="Unavailable" component={UnavailableRoute} />
        <Stack.Screen name="Denied" component={DeniedRoute} options={{ gestureEnabled: false }} />
        <Stack.Screen name="Review" component={ReviewRoute} options={{ gestureEnabled: false }} />
        <Stack.Screen name="Bound" component={BoundRoute} options={{ gestureEnabled: false }} />
        <Stack.Screen name="Home" component={HomeRoute} options={{ gestureEnabled: false }} />
      </Stack.Navigator>
    </NavigationContainer>
  );
}
