import { useEffect, useState, type ReactNode } from 'react';
import { Animated } from 'react-native';

import { duration, space } from '../theme';
import { haptic, useReducedMotion } from './feedback';

/**
 * A wrong PIN or code (components.md §2.4, challenges.md): one 4 pt shake and an `error`
 * haptic each time `trigger` changes to a new non-zero value. With reduced motion the shake is
 * skipped; the haptic and the message stay.
 */
export function Shake({ trigger, children }: { trigger: number; children: ReactNode }) {
  const reduced = useReducedMotion();
  const [x] = useState(() => new Animated.Value(0));
  useEffect(() => {
    if (!trigger) return;
    haptic('error');
    if (reduced) return;
    const step = duration.fast / 4;
    const to = (value: number) =>
      Animated.timing(x, { toValue: value, duration: step, useNativeDriver: true });
    Animated.sequence([to(space[2]), to(-space[2]), to(space[2] / 2), to(0)]).start();
  }, [trigger, reduced, x]);
  return (
    <Animated.View testID="shake" style={{ transform: [{ translateX: x }] }}>
      {children}
    </Animated.View>
  );
}
