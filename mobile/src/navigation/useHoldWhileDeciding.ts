import { useEffect } from 'react';
import { BackHandler, Platform } from 'react-native';

/**
 * ADR-0052 5.7 Q8: while a send is deciding (in flight, or with no answer yet) neither the iOS
 * swipe nor Android back leaves the screen. The person stays with the manual "Tentar de novo"
 * (same key); an explicit close still goes Home and the same draft resumes its key.
 */
export function useHoldWhileDeciding(
  navigation: { setOptions: (options: { gestureEnabled: boolean }) => void },
  deciding: boolean,
): void {
  useEffect(() => navigation.setOptions({ gestureEnabled: !deciding }), [deciding, navigation]);
  useEffect(() => {
    if (Platform.OS !== 'android' || !deciding) return;
    const sub = BackHandler.addEventListener('hardwareBackPress', () => true);
    return () => sub.remove();
  }, [deciding]);
}
