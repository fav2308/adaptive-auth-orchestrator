import { View } from 'react-native';

import type { ErrorCopy } from '../api/errors';
import { useI18n } from '../i18n/I18nProvider';
import { space } from '../theme';
import { Banner, Button, Icon, Screen, Text } from '../ui';

export interface BindingScreenProps {
  busy: boolean;
  error: ErrorCopy | null;
  onContinue: () => void;
}

/** LOG-12: binding explained, before the `profile_change` decision. No skip. */
export function BindingScreen({ busy, error, onContinue }: BindingScreenProps) {
  const { t } = useI18n();
  return (
    <Screen
      testID="binding"
      footer={<Button label={t('login.bind.cta')} onPress={onContinue} loading={busy} />}
    >
      <Icon name="phoneLink" size={40} />
      <Text variant="title2" accessibilityRole="header">
        {t('login.bind.title')}
      </Text>
      <View style={{ gap: space[3] }}>
        <Text>{`•  ${t('login.bind.b1')}`}</Text>
        <Text>{`•  ${t('login.bind.b2')}`}</Text>
      </View>
      {error ? (
        <Banner
          variant="danger"
          title={t(error.title, error.params)}
          body={error.body ? t(error.body) : undefined}
          alert
        />
      ) : null}
      {busy ? (
        <Text variant="footnote" color="muted" accessibilityLiveRegion="polite">
          {t('common.progress.deciding')}
        </Text>
      ) : null}
    </Screen>
  );
}
