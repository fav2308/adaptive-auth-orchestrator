import { Alert, View } from 'react-native';

import type { ErrorCopy } from '../api/errors';
import { useI18n } from '../i18n/I18nProvider';
import { space } from '../theme';
import { Banner, Button, OrlaMark, PinPad, Screen, Text } from '../ui';

export interface PasswordScreenProps {
  /** `unlock`: LOG-01 on a remembered account; `new`: LOG-11 after the picker. */
  mode: 'unlock' | 'new';
  firstName: string;
  busy: boolean;
  error: ErrorCopy | null;
  /** Shown once on arrival, e.g. after the 10-minute idle timeout. */
  notice?: 'idle' | null;
  resetKey: number;
  onSubmit: (password: string) => void;
  onRetry?: () => void;
  onSwitchAccount?: () => void;
}

/** LOG-01 (password path) and LOG-11. No time limit on this screen. */
export function PasswordScreen({
  mode,
  firstName,
  busy,
  error,
  notice,
  resetKey,
  onSubmit,
  onRetry,
  onSwitchAccount,
}: PasswordScreenProps) {
  const { t } = useI18n();
  const offline = error?.title === 'login.unlock.offline';
  const askSwitch = () =>
    Alert.alert(t('login.unlock.switch_confirm.title'), t('login.unlock.switch_confirm.body'), [
      { text: t('common.action.cancel'), style: 'cancel' },
      {
        text: t('login.unlock.switch_confirm.cta'),
        style: 'destructive',
        onPress: onSwitchAccount,
      },
    ]);
  return (
    <Screen
      testID="password"
      footer={
        mode === 'unlock' && onSwitchAccount ? (
          <Button
            label={`${t('login.unlock.not_you')} ${t('login.unlock.switch_account')}`}
            variant="tertiary"
            onPress={askSwitch}
            disabled={busy}
          />
        ) : undefined
      }
    >
      <View style={{ alignItems: 'center', gap: space[4] }}>
        <OrlaMark size={48} />
        <Text variant="title2" align="center" accessibilityRole="header">
          {t('login.unlock.greeting', { first_name: firstName })}
        </Text>
        <Text variant="body" color="text2" align="center">
          {mode === 'unlock' ? t('login.unlock.password_title') : t('login.new.password_title')}
        </Text>
      </View>

      {notice === 'idle' && !error ? (
        <Banner variant="info" title={t('login.unlock.idle')} />
      ) : null}

      {error ? (
        <Banner
          variant={offline ? 'offline' : 'danger'}
          title={t(error.title, error.params)}
          body={error.body ? t(error.body) : undefined}
          alert
          testID="password-error"
        />
      ) : null}
      {offline && onRetry ? (
        <Button
          label={t('common.action.retry')}
          variant="secondary"
          onPress={onRetry}
          loading={busy}
        />
      ) : null}

      <PinPad key={resetKey} onComplete={onSubmit} disabled={busy} />

      {busy ? (
        <Text variant="footnote" color="muted" align="center" accessibilityLiveRegion="polite">
          {t('common.progress.deciding')}
        </Text>
      ) : null}
    </Screen>
  );
}
