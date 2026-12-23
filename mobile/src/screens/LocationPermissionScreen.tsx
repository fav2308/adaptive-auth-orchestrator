import { View } from 'react-native';

import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Banner, Button, Icon, Screen, Text } from '../ui';

export type LocationAsk = 'idle' | 'asking' | 'granted' | 'denied';

export interface LocationPermissionScreenProps {
  state: LocationAsk;
  onAllow: () => void;
  onNotNow: () => void;
  onContinue: () => void;
}

/**
 * ONB-11: our own explainer before the OS dialog (when in use only). Saying no keeps the app
 * working: `geo` goes as `denied` and `wifi_hash` as null on Android (it needs location).
 */
export function LocationPermissionScreen({
  state,
  onAllow,
  onNotNow,
  onContinue,
}: LocationPermissionScreenProps) {
  const { t } = useI18n();
  const { colors } = useTheme();
  const done = state === 'granted' || state === 'denied';
  return (
    <Screen
      testID="permission-location"
      footer={
        done ? (
          <Button label={t('common.action.continue')} onPress={onContinue} />
        ) : (
          <>
            <Button label={t('onb.location.cta')} onPress={onAllow} loading={state === 'asking'} />
            <Button
              label={t('common.action.not_now')}
              variant="tertiary"
              onPress={onNotNow}
              disabled={state === 'asking'}
            />
          </>
        )
      }
    >
      <View style={{ flexDirection: 'row', gap: space[3] }}>
        <Icon name="pin" size={layout.iconSize.xl} />
        <Icon name="wifi" size={layout.iconSize.xl} />
      </View>
      <Text variant="title2" accessibilityRole="header">
        {t('onb.location.title')}
      </Text>
      {(['location', 'wifi'] as const).map((row) => (
        <View
          key={row}
          accessible
          style={{
            backgroundColor: colors.surface,
            borderColor: colors.border,
            borderWidth: 1,
            borderRadius: radius.md,
            padding: layout.cardPadding,
            gap: space[2],
          }}
        >
          <Text variant="overline" color="muted">
            {t('onb.location.reads').toUpperCase()}
          </Text>
          <Text>{t(`onb.location.row.${row}.reads`)}</Text>
          <Text variant="overline" color="muted">
            {t('onb.location.leaves').toUpperCase()}
          </Text>
          <Text>{t(`onb.location.row.${row}.leaves`)}</Text>
        </View>
      ))}
      <Text color="text2">{t('onb.location.if_no')}</Text>
      {state === 'granted' ? <Banner variant="ok" title={t('onb.location.granted')} /> : null}
      {state === 'denied' ? <Banner variant="info" title={t('onb.location.denied_note')} /> : null}
    </Screen>
  );
}
