import { View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { radius, space, useTheme } from '../theme';
import { Text } from './Text';

/** The amber "SIMULADO" pill (README "The SIMULADO marker"), read as a full sentence. */
export function SyntheticBadge() {
  const { colors } = useTheme();
  const { t } = useI18n();
  return (
    <View
      accessible
      accessibilityLabel={t('a11y.synthetic')}
      testID="synthetic-badge"
      style={{
        alignSelf: 'flex-start',
        minHeight: 20,
        justifyContent: 'center',
        paddingHorizontal: space[3],
        borderRadius: radius.pill,
        borderWidth: 1,
        borderColor: colors.syntheticBorder,
        backgroundColor: colors.syntheticBg,
      }}
    >
      <Text variant="overline" color="synthetic">
        {t('common.synthetic.badge')}
      </Text>
    </View>
  );
}
