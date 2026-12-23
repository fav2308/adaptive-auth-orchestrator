import { View } from 'react-native';

import type { DeniedVariant } from '../flow/authFlow';
import type { CopyKey } from '../i18n';
import { useI18n } from '../i18n/I18nProvider';
import { radius, space, useTheme } from '../theme';
import { Button, Icon, Screen, Text } from '../ui';

export interface DeniedScreenProps {
  variant: DeniedVariant;
  onBack: () => void;
  onRestart: () => void;
  onNotMe: () => void;
}

const TITLES: Record<DeniedVariant, CopyKey> = {
  login: 'login.denied.title',
  challenge_failed: 'chal.failed.attempts.title',
  challenge_expired: 'chal.failed.expired.title',
};

/**
 * LOG-04 / CHL-20 login variant and CHL-21 (attempts used, expired). A calm, final stop: no
 * reason code, red only on the icon frame, always a safe next step.
 */
export function DeniedScreen({ variant, onBack, onRestart, onNotMe }: DeniedScreenProps) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const expired = variant === 'challenge_expired';
  return (
    <Screen
      testID="denied"
      footer={
        <>
          {expired ? (
            <Button label={t('chal.otp.restart')} onPress={onRestart} />
          ) : (
            <Button label={t('common.action.back')} onPress={onBack} />
          )}
          {!expired ? (
            <Button label={t('chal.denied.not_me')} variant="tertiary" onPress={onNotMe} />
          ) : null}
        </>
      }
    >
      <View
        style={{
          alignSelf: 'flex-start',
          padding: space[4],
          borderRadius: radius.pill,
          backgroundColor: expired ? colors.surface2 : colors.dangerBg,
        }}
      >
        <Icon name="shield" color={expired ? 'muted' : 'danger'} size={32} />
      </View>
      <Text variant="title2" accessibilityRole="header" accessibilityLiveRegion="assertive">
        {t(TITLES[variant])}
      </Text>
      <Text color="text2">
        {expired
          ? t('chal.failed.expired.body')
          : variant === 'login'
            ? t('login.denied.body')
            : t('chal.denied.body')}
      </Text>
      {!expired ? (
        <View style={{ gap: space[3] }}>
          <Text variant="bodyStrong">{t('chal.denied.next.title')}</Text>
          <Text color="text2">{`•  ${t('chal.denied.next.retry_later')}`}</Text>
          <Text color="text2">{`•  ${t('chal.denied.next.usual_phone')}`}</Text>
          <Text color="text2">{`•  ${t('chal.denied.next.chat')}`}</Text>
        </View>
      ) : null}
    </Screen>
  );
}
