import { View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { space } from '../theme';
import { Button, DemoTrigger, OrlaMark, Screen, SyntheticBadge, Text } from '../ui';

export interface WelcomeScreenProps {
  onOpenAccount: () => void;
  onHaveAccount: () => void;
  /** Demo mode only: the long-press on the mark opens the demo panel. */
  onOpenDemo?: () => void;
}

/** ONB-01 Welcome. Opening an account is a stub until onboarding ships (5.6/5.7). */
export function WelcomeScreen({ onOpenAccount, onHaveAccount, onOpenDemo }: WelcomeScreenProps) {
  const { t } = useI18n();
  return (
    <Screen
      testID="welcome"
      footer={
        <>
          <Button label={t('onb.welcome.cta_open')} onPress={onOpenAccount} />
          <Button
            label={t('onb.welcome.cta_have_account')}
            variant="secondary"
            onPress={onHaveAccount}
          />
        </>
      }
    >
      <View style={{ flex: 1, justifyContent: 'center', gap: space[5] }}>
        <DemoTrigger onOpen={onOpenDemo}>
          <OrlaMark size={56} wordmark />
        </DemoTrigger>
        <SyntheticBadge />
        <Text variant="title1" accessibilityRole="header">
          {t('onb.welcome.title')}
        </Text>
        <Text variant="title3" color="text2">
          {t('common.brand.line')}
        </Text>
        <Text variant="body" color="text2">
          {t('onb.welcome.body')}
        </Text>
      </View>
    </Screen>
  );
}
