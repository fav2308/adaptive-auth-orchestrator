import { Alert, Pressable, View } from 'react-native';

import { formatBRL, HIDDEN_MONEY } from '../format/money';
import { useI18n } from '../i18n/I18nProvider';
import { layout, radius, space, useTheme } from '../theme';
import { Button, Icon, Screen, SyntheticBadge, Text, VersionTaps } from '../ui';

export type BalanceState =
  { kind: 'loading' } | { kind: 'ready'; balance: string } | { kind: 'error' };

export interface HomeScreenProps {
  firstName: string;
  balance: BalanceState;
  hidden: boolean;
  onToggleHidden: () => void;
  onRetry: () => void;
  onSignOut: () => void;
  /** SEC-40 (the Security tab arrives with 5.7; this is its "O que lemos" entry). */
  onOpenSignals?: () => void;
  version?: string;
  /** Demo mode only: 7 taps on the version open the demo panel. */
  onOpenDemo?: () => void;
}

/**
 * A minimal HOME-01 so login lands somewhere: greeting, SIMULADO marker, the balance card with
 * the hide toggle. Quick actions, activity and the protected card arrive with Pix (5.7).
 */
export function HomeScreen({
  firstName,
  balance,
  hidden,
  onToggleHidden,
  onRetry,
  onSignOut,
  onOpenSignals,
  version,
  onOpenDemo,
}: HomeScreenProps) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();

  const askSignOut = () =>
    Alert.alert(t('login.unlock.switch_confirm.title'), t('login.unlock.switch_confirm.body'), [
      { text: t('common.action.cancel'), style: 'cancel' },
      { text: t('login.unlock.switch_confirm.cta'), style: 'destructive', onPress: onSignOut },
    ]);

  const amount = balance.kind === 'ready' ? formatBRL(balance.balance, locale) : null;

  return (
    <Screen
      testID="home"
      footer={
        <Button
          label={t('login.unlock.switch_confirm.cta')}
          variant="tertiary"
          onPress={askSignOut}
        />
      }
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[3], flexWrap: 'wrap' }}>
        <Text variant="title3" accessibilityRole="header" style={{ flexShrink: 1 }}>
          {t('home.header.greeting', { first_name: firstName })}
        </Text>
        <SyntheticBadge />
        <View style={{ flex: 1 }} />
        <Pressable
          accessibilityRole="switch"
          accessibilityLabel={t('a11y.home.hide_balance')}
          accessibilityState={{ checked: hidden }}
          onPress={onToggleHidden}
          style={{
            minWidth: layout.hitTargetMin,
            minHeight: layout.hitTargetMin,
            alignItems: 'center',
            justifyContent: 'center',
          }}
          testID="hide-balance"
        >
          <Icon name={hidden ? 'eyeOff' : 'eye'} color="text" />
        </Pressable>
      </View>

      <View
        style={{
          backgroundColor: colors.heroTop,
          borderRadius: radius.lg,
          padding: layout.cardPadding + space[2],
          gap: space[3],
        }}
      >
        <Text variant="overline" color="onHeroMuted">
          {t('home.balance.label').toUpperCase()}
        </Text>
        {balance.kind === 'loading' ? (
          <View
            accessible
            accessibilityLabel={t('a11y.common.loading')}
            style={{
              height: space[8],
              width: '60%',
              borderRadius: radius.sm,
              backgroundColor: colors.heroBottom,
            }}
          />
        ) : null}
        {balance.kind === 'error' ? (
          <View style={{ gap: space[3] }}>
            <Text color="onHero" accessibilityRole="alert">
              {t('home.balance.error')}
            </Text>
            <Button label={t('common.action.retry')} variant="secondary" onPress={onRetry} />
          </View>
        ) : null}
        {amount !== null ? (
          <Text
            variant="amountL"
            color="onHero"
            accessibilityLabel={
              hidden ? t('a11y.home.balance_hidden') : t('a11y.home.balance_value', { amount })
            }
            testID="balance"
          >
            {hidden ? HIDDEN_MONEY : amount}
          </Text>
        ) : null}
      </View>
      {onOpenSignals ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t('sec.hub.signals')}
          onPress={onOpenSignals}
          style={{
            minHeight: layout.listItemMinHeight,
            flexDirection: 'row',
            alignItems: 'center',
            gap: space[4],
            paddingHorizontal: layout.cardPadding,
            borderRadius: radius.md,
            backgroundColor: colors.surface,
            borderWidth: 1,
            borderColor: colors.border,
          }}
          testID="open-signals"
        >
          <Icon name="shield" />
          <Text variant="bodyStrong" style={{ flex: 1 }}>
            {t('sec.hub.signals')}
          </Text>
        </Pressable>
      ) : null}
      <Text variant="footnote" color="muted">
        {t('common.synthetic.note')}
      </Text>
      {version ? <VersionTaps version={version} onOpenDemo={onOpenDemo} /> : null}
    </Screen>
  );
}
