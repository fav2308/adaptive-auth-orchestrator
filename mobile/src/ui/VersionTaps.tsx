import { useRef } from 'react';
import { Pressable } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout } from '../theme';
import { haptic } from './feedback';
import { Text } from './Text';

export const VERSION_TAPS = 7;
const WINDOW_MS = 3000;

/**
 * "Versão X.Y.Z" (Você > Sobre in the design). With the demo panel available, 7 taps within
 * 3 s open it, and an accessibility action does the same; otherwise it is plain text.
 */
export function VersionTaps({
  version,
  onOpenDemo,
  clock = Date.now,
}: {
  version: string;
  onOpenDemo?: () => void;
  clock?: () => number;
}) {
  const { t } = useI18n();
  const taps = useRef<number[]>([]);
  const label = t('show.you.version', { version });
  if (!onOpenDemo) {
    return (
      <Text variant="footnote" color="muted" align="center">
        {label}
      </Text>
    );
  }
  const open = () => {
    haptic('warning');
    onOpenDemo();
  };
  return (
    <Pressable
      accessibilityRole="text"
      accessibilityLabel={label}
      accessibilityActions={[{ name: 'openDemo', label: t('a11y.demo.open_action') }]}
      onAccessibilityAction={(event) => {
        if (event.nativeEvent.actionName === 'openDemo') open();
      }}
      onPress={() => {
        const now = clock();
        taps.current = [...taps.current.filter((at) => now - at < WINDOW_MS), now];
        if (taps.current.length >= VERSION_TAPS) {
          taps.current = [];
          open();
        }
      }}
      style={{ minHeight: layout.hitTargetMin, justifyContent: 'center' }}
      testID="version-taps"
    >
      <Text variant="footnote" color="muted" align="center">
        {label}
      </Text>
    </Pressable>
  );
}
