import type { ReactNode } from 'react';
import { Pressable } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { haptic } from './feedback';

/** demo-panel.md: a 2 s long-press on the Orla mark opens the demo panel. */
export const DEMO_LONG_PRESS_MS = 2000;

/**
 * Wraps the Orla mark. Only when the panel is available (`onOpen` set): a 2 s long-press with a
 * `warning` haptic, and an accessibility action so VoiceOver and TalkBack users can open it too.
 * Otherwise the mark is rendered as is, with no hidden gesture.
 */
export function DemoTrigger({ onOpen, children }: { onOpen?: () => void; children: ReactNode }) {
  const { t } = useI18n();
  if (!onOpen) return <>{children}</>;
  const open = () => {
    haptic('warning');
    onOpen();
  };
  return (
    <Pressable
      accessible
      accessibilityRole="image"
      accessibilityLabel={t('a11y.logo')}
      accessibilityActions={[{ name: 'openDemo', label: t('a11y.demo.open_action') }]}
      onAccessibilityAction={(event) => {
        if (event.nativeEvent.actionName === 'openDemo') open();
      }}
      delayLongPress={DEMO_LONG_PRESS_MS}
      onLongPress={open}
      testID="demo-trigger"
    >
      {children}
    </Pressable>
  );
}
