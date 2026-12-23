import { View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { space, useTheme } from '../theme';
import { OrlaMark, SyntheticBadge, Text } from '../ui';

/** Splash: the lockup, the brand line and the SIMULADO marker (README, brand.md). */
export function SplashScreen({ failed = false }: { failed?: boolean }) {
  const { colors } = useTheme();
  const { t } = useI18n();
  return (
    <View
      testID="splash"
      style={{
        flex: 1,
        alignItems: 'center',
        justifyContent: 'center',
        gap: space[5],
        backgroundColor: colors.bg,
      }}
    >
      <OrlaMark size={64} wordmark />
      <Text variant="title3" color="text2" align="center">
        {t('common.brand.line')}
      </Text>
      <View style={{ alignItems: 'center' }}>
        <SyntheticBadge />
      </View>
      {failed ? (
        <Text variant="callout" color="danger" align="center" accessibilityRole="alert">
          {t('common.error.generic.title')}
        </Text>
      ) : null}
    </View>
  );
}
