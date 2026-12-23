import { useNavigation, type NavigationProp } from '@react-navigation/native';
import { useCallback } from 'react';

import { describeError } from '../api/errors';
import type { Operation } from '../api/types';
import { useServices } from '../flow/AppServices';
import type { PixOutcome } from '../flow/pixFlow';
import { periodAt } from '../pix/period';
import type { ReviewNotice } from '../screens/pix/PixReviewScreen';
import type { RootStackParamList } from './types';

/** The context strip of a Pix challenge: the draft's, else the operation's. */
export function pixContext(
  draft: { amount: string | null; recipient: { name: string } } | null,
  operation: Operation | null,
) {
  return {
    amount: operation?.amount_brl ?? draft?.amount ?? '0.00',
    name: operation?.details.recipient_name ?? draft?.recipient.name ?? '',
  };
}

/**
 * Turns a Pix outcome into navigation. Final screens (sent, held, not sent) replace the flow
 * over Home, so back never returns into a send; what the current screen shows inline (no
 * answer yet, a limit, an error) comes back as a notice.
 */
export function usePixOutcome() {
  const navigation = useNavigation<NavigationProp<RootStackParamList>>();
  const { pix, signals } = useServices();
  return useCallback(
    (outcome: PixOutcome): ReviewNotice | null => {
      type Final = {
        [K in 'PixSent' | 'PixHeld' | 'PixDenied']: { name: K; params: RootStackParamList[K] };
      }['PixSent' | 'PixHeld' | 'PixDenied'];
      const final = (route: Final) =>
        navigation.reset({ index: 1, routes: [{ name: 'Home' }, route] });
      switch (outcome.kind) {
        case 'sent':
          final({
            name: 'PixSent',
            params: {
              operation: outcome.operation,
              released: outcome.released,
              releasedAt: outcome.released ? signals.clock() : null,
            },
          });
          return null;
        case 'held':
          final({ name: 'PixHeld', params: { operation: outcome.operation, why: outcome.why } });
          return null;
        case 'denied':
          final({
            name: 'PixDenied',
            params: { variant: outcome.variant, period: periodAt(signals.clock()) },
          });
          return null;
        case 'challenge':
          navigation.navigate('PixChallenge', {
            challenge: outcome.challenge,
            context: pixContext(pix.draft, outcome.operation),
          });
          return null;
        case 'over_limit':
          return { kind: 'over_limit', period: outcome.period };
        case 'insufficient_funds':
          return { kind: 'insufficient_funds' };
        case 'unconfirmed':
          return { kind: 'unconfirmed' };
        case 'unavailable':
          return {
            kind: 'error',
            error: { title: 'common.error.generic.title', body: 'common.error.generic.body' },
          };
        case 'error':
          return { kind: 'error', error: describeError(outcome.error, 'challenge') };
      }
    },
    [navigation, pix, signals],
  );
}
