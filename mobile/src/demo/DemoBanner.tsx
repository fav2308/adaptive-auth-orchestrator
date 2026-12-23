import { Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useI18n } from '../i18n/I18nProvider';
import { demo, layout, space } from '../theme';
import { Mono, Stripes } from './DemoUi';

/** demo-panel.md: the 28 pt strip under the status bar. */
export const DEMO_BANNER_HEIGHT = 28;
const BANNER_SLOP = (layout.hitTargetMin - DEMO_BANNER_HEIGHT) / 2;

/**
 * The persistent DEMO banner (ADR-0052 §3): part of the layout above every screen (content
 * moves down), never a floating overlay over a bank message. Tapping it opens the panel.
 */
export function DemoBanner({ scenario, onPress }: { scenario: string; onPress: () => void }) {
  const { t } = useI18n();
  const insets = useSafeAreaInsets();
  return (
    <View style={{ backgroundColor: demo.bg, paddingTop: insets.top }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={t('a11y.demo.banner', { scenario })}
        onPress={onPress}
        // 28 pt strip, 48 pt target (layout.hitTargetMin).
        hitSlop={{ top: BANNER_SLOP, bottom: BANNER_SLOP }}
        testID="demo-banner"
        style={{
          minHeight: DEMO_BANNER_HEIGHT,
          flexDirection: 'row',
          alignItems: 'center',
          gap: space[3],
          borderBottomWidth: 2,
          borderBottomColor: demo.accent,
        }}
      >
        <Stripes height={DEMO_BANNER_HEIGHT} />
        <View style={{ flex: 1, alignItems: 'center' }}>
          <Mono color="accent">{t('demo.banner', { scenario })}</Mono>
        </View>
        <Stripes height={DEMO_BANNER_HEIGHT} />
      </Pressable>
    </View>
  );
}
