import { useI18n } from '../i18n/I18nProvider';
import { Button, Icon, Screen, Text } from '../ui';

export interface UnavailableScreenProps {
  busy: boolean;
  onRetry: () => void;
  onStatus: () => void;
}

/**
 * LOG-05: the bank could not get a security decision (503 ORCHESTRATOR_UNAVAILABLE, ADR-0052
 * q1). Calm and neutral: not the customer's fault, not a block, no error haptic. "Tentar de
 * novo" resends the same action (the bank records only successes, so it runs again).
 */
export function UnavailableScreen({ busy, onRetry, onStatus }: UnavailableScreenProps) {
  const { t } = useI18n();
  return (
    <Screen
      testID="unavailable"
      footer={
        <>
          <Button label={t('login.unavailable.retry')} onPress={onRetry} loading={busy} />
          <Button label={t('login.unavailable.status')} variant="tertiary" onPress={onStatus} />
        </>
      }
    >
      <Icon name="cloudOff" color="muted" size={40} />
      <Text variant="title2" accessibilityRole="header">
        {t('login.unavailable.title')}
      </Text>
      <Text color="text2">{t('login.unavailable.body')}</Text>
      {busy ? (
        <Text variant="footnote" color="muted" accessibilityLiveRegion="polite">
          {t('common.progress.deciding')}
        </Text>
      ) : null}
    </Screen>
  );
}
