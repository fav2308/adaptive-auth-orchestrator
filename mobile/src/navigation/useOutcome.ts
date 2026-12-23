import { useNavigation, type NavigationProp } from '@react-navigation/native';
import { useCallback } from 'react';

import { describeError, type ErrorContext, type ErrorCopy } from '../api/errors';
import type { FlowOutcome } from '../flow/authFlow';
import { useServices } from '../flow/AppServices';
import { afterLoginRoute } from './afterLogin';
import type { RootStackParamList } from './types';

/**
 * Turns a flow outcome into navigation. Returns the copy of an error the current screen shows
 * inline, or null when it navigated.
 */
export function useOutcome(context: ErrorContext = 'login') {
  const navigation = useNavigation<NavigationProp<RootStackParamList>>();
  const { pending, signals } = useServices();
  return useCallback(
    (outcome: FlowOutcome): ErrorCopy | null => {
      switch (outcome.kind) {
        case 'home':
          // Keep only who is signed in (for the unlock screen after a timeout).
          pending.start(outcome.session);
          navigation.reset({
            index: 0,
            routes: [
              { name: outcome.origin === 'binding' ? 'Bound' : afterLoginRoute(signals.settings) },
            ],
          });
          return null;
        case 'challenge':
          pending.setFlowToken(outcome.flowToken);
          navigation.navigate('Challenge', {
            challenge: outcome.challenge,
            origin: outcome.origin,
          });
          return null;
        case 'denied':
          pending.forgetPassword();
          navigation.navigate('Denied', { variant: outcome.variant, why: outcome.why });
          return null;
        case 'review':
          pending.forgetPassword();
          navigation.navigate('Review');
          return null;
        case 'needs_binding':
          navigation.navigate('Binding');
          return null;
        case 'replace_device':
          navigation.navigate('ReplaceDevice', { devices: outcome.devices });
          return null;
        case 'unavailable':
          navigation.navigate('Unavailable');
          return null;
        case 'error':
          return describeError(outcome.error, context);
      }
    },
    [navigation, pending, signals, context],
  );
}
