import {
  createNavigationContainerRef,
  DarkTheme,
  DefaultTheme,
  NavigationContainer,
} from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { useEffect, useMemo, useState } from 'react';
import { AppState, View } from 'react-native';

import { DemoBanner } from '../demo/DemoBanner';
import { DemoPanelRoute } from '../demo/DemoPanelRoute';
import type { ActiveScenario } from '../demo/scenarios';
import { useServices } from '../flow/AppServices';
import { TouchCapture } from '../signals/SignalsContext';
import { useTheme } from '../theme';
import { useReducedMotion } from '../ui';
import {
  BindingRoute,
  BoundRoute,
  ChallengeRoute,
  ComingSoonRoute,
  CustomerPickerRoute,
  DeniedRoute,
  PasswordRoute,
  ReplaceDeviceRoute,
  ReviewRoute,
  UnavailableRoute,
  WelcomeRoute,
} from './routes';
import {
  PermissionLocationRoute,
  PermissionRhythmRoute,
  PrivacyRoute,
  SignalsRoute,
} from './signalRoutes';
import {
  PixAmountRoute,
  PixChallengeRoute,
  PixDeniedRoute,
  PixHeldRoute,
  PixKeyRoute,
  PixReceiptRoute,
  PixRecipientRoute,
  PixReviewRoute,
  PixSentRoute,
  StatementRoute,
} from './pixRoutes';
import { HomeRoute, SecDevicesRoute, SecLimitsRoute, SecLoginsRoute } from './tabs';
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
  const { client, account, pending, signals, startAt, scenarios, demoEnabled } = useServices();
  const theme = useTheme();
  const reducedMotion = useReducedMotion();
  const [scenario, setScenario] = useState<ActiveScenario | null>(scenarios.current);
  useEffect(() => scenarios.subscribe(setScenario), [scenarios]);
  // ONB-02 comes first on an install that has not seen it; then where the restart asked, else
  // unlock for a remembered account, else the welcome.
  const [initialRoute] = useState<keyof RootStackParamList>(() =>
    !signals.settings.current.consent ? 'Privacy' : (startAt ?? (account ? 'Password' : 'Welcome')),
  );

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
    <View style={{ flex: 1, backgroundColor: theme.colors.bg }}>
      {demoEnabled && scenario ? (
        <DemoBanner
          scenario={scenario.id}
          onPress={() => navigationRef.isReady() && navigationRef.navigate('DemoPanel')}
        />
      ) : null}
      <TouchCapture>
        <NavigationContainer ref={navigationRef} theme={navTheme}>
          <Stack.Navigator
            initialRouteName={initialRoute}
            screenOptions={{ headerShown: false, animation: 'fade' }}
          >
            <Stack.Screen name="Privacy" component={PrivacyRoute} />
            <Stack.Screen
              name="PermissionLocation"
              component={PermissionLocationRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen
              name="PermissionRhythm"
              component={PermissionRhythmRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen name="Signals" component={SignalsRoute} />
            <Stack.Screen
              name="DemoPanel"
              component={DemoPanelRoute}
              options={{
                presentation: 'modal',
                animation: reducedMotion ? 'fade' : 'slide_from_bottom',
              }}
            />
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
            <Stack.Screen
              name="Denied"
              component={DeniedRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen
              name="Review"
              component={ReviewRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen name="Bound" component={BoundRoute} options={{ gestureEnabled: false }} />
            <Stack.Screen name="Home" component={HomeRoute} options={{ gestureEnabled: false }} />
            <Stack.Screen name="Statement" component={StatementRoute} />
            <Stack.Screen name="PixKey" component={PixKeyRoute} />
            <Stack.Screen name="PixRecipient" component={PixRecipientRoute} />
            <Stack.Screen name="PixAmount" component={PixAmountRoute} />
            <Stack.Screen name="PixReview" component={PixReviewRoute} />
            <Stack.Screen
              name="PixChallenge"
              component={PixChallengeRoute}
              options={{ gestureEnabled: false }}
            />
            {/* Final screens: no back gesture; close goes Home (README "Back behaviour"). */}
            <Stack.Screen
              name="PixSent"
              component={PixSentRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen name="PixReceipt" component={PixReceiptRoute} />
            <Stack.Screen
              name="PixDenied"
              component={PixDeniedRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen
              name="PixHeld"
              component={PixHeldRoute}
              options={{ gestureEnabled: false }}
            />
            <Stack.Screen name="SecDevices" component={SecDevicesRoute} />
            <Stack.Screen name="SecLogins" component={SecLoginsRoute} />
            <Stack.Screen name="SecLimits" component={SecLimitsRoute} />
          </Stack.Navigator>
        </NavigationContainer>
      </TouchCapture>
    </View>
  );
}
