import { useEffect } from 'react';

import { useI18n } from '../i18n/I18nProvider';
import { Button, haptic, Icon, Screen, Text } from '../ui';

/** LOG-15: this install is now trusted. */
export function BoundScreen({ onContinue }: { onContinue: () => void }) {
  const { t } = useI18n();
  useEffect(() => haptic('success'), []);
  return (
    <Screen testID="bound" footer={<Button label={t('login.bound.cta')} onPress={onContinue} />}>
      <Icon name="check" color="ok" size={40} />
      <Text variant="title2" accessibilityRole="header" accessibilityLiveRegion="polite">
        {t('login.bound.title')}
      </Text>
      <Text color="text2">{t('login.bound.note')}</Text>
    </Screen>
  );
}
