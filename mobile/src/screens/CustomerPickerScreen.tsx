import { Pressable, View } from 'react-native';

import type { CustomerCard } from '../api/types';
import type { ErrorCopy } from '../api/errors';
import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Banner, Button, Screen, Text } from '../ui';

export type PickerState =
  | { kind: 'loading' }
  | { kind: 'ready'; customers: CustomerCard[] }
  | { kind: 'error'; error: ErrorCopy; offline: boolean };

export interface CustomerPickerScreenProps {
  state: PickerState;
  onPick: (customer: CustomerCard) => void;
  onRetry: () => void;
  onOpenAccount: () => void;
}

function lastDigits(masked: string): string {
  return masked.replace(/\D/g, '').slice(-2);
}

/** LOG-10: pick the synthetic customer of the account (demo mode only, GET /v1/customers). */
export function CustomerPickerScreen({
  state,
  onPick,
  onRetry,
  onOpenAccount,
}: CustomerPickerScreenProps) {
  const { colors } = useTheme();
  const { t } = useI18n();
  return (
    <Screen testID="customer-picker">
      <Text variant="title2" accessibilityRole="header">
        {t('login.new.title')}
      </Text>
      <Text color="text2">{t('login.new.body')}</Text>

      {state.kind === 'loading' ? (
        <View accessible accessibilityLabel={t('a11y.common.loading')} style={{ gap: space[3] }}>
          {[0, 1, 2].map((i) => (
            <View
              key={i}
              style={{
                height: layout.listItemMinHeight,
                borderRadius: radius.md,
                backgroundColor: colors.skeleton,
              }}
            />
          ))}
        </View>
      ) : null}

      {state.kind === 'error' ? (
        <>
          <Banner
            variant={state.offline ? 'offline' : 'danger'}
            title={state.offline ? t('login.new.offline') : t(state.error.title)}
            body={!state.offline && state.error.body ? t(state.error.body) : undefined}
            alert
          />
          <Button label={t('common.action.retry')} variant="secondary" onPress={onRetry} />
        </>
      ) : null}

      {state.kind === 'ready' && state.customers.length === 0 ? (
        <>
          <Text color="text2">{t('login.new.empty')}</Text>
          <Button label={t('login.new.open_account')} variant="secondary" onPress={onOpenAccount} />
        </>
      ) : null}

      {state.kind === 'ready' && state.customers.length > 0 ? (
        <View accessibilityLabel={t('a11y.onb.persona.group')} style={{ gap: space[3] }}>
          {state.customers.map((c) => (
            <Pressable
              key={c.handle}
              accessibilityRole="button"
              accessibilityLabel={`${c.first_name}, ${t('a11y.common.cpf_masked', {
                last_digits: lastDigits(c.masked_cpf),
              })}`}
              onPress={() => onPick(c)}
              style={({ pressed }) => ({
                minHeight: layout.listItemMinHeight,
                padding: layout.cardPadding,
                borderRadius: radius.md,
                borderWidth: 1,
                borderColor: colors.border,
                backgroundColor: pressed ? colors.surface2 : colors.surface,
                justifyContent: 'center',
                gap: space[1],
              })}
            >
              <Text variant="bodyStrong">{c.first_name}</Text>
              <Text variant="footnote" color="muted">
                {t('common.field.cpf')} {c.masked_cpf}
              </Text>
            </Pressable>
          ))}
        </View>
      ) : null}
    </Screen>
  );
}
