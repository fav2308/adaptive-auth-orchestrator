import { Pressable, RefreshControl, View } from 'react-native';

import type { Operation } from '../api/types';
import { formatTime } from '../format/date';
import { formatBRL, HIDDEN_MONEY } from '../format/money';
import { useI18n } from '../i18n/I18nProvider';
import type { ActivityRow, Protection } from '../pix/activity';
import { layout, radius, space, useTheme } from '../theme';
import {
  Banner,
  Button,
  Card,
  Icon,
  Loading,
  Screen,
  SectionTitle,
  SoonPill,
  SyntheticBadge,
  Text,
  type IconName,
} from '../ui';
import { ActivityList } from './ActivityList';

export type BalanceState =
  | { kind: 'loading' }
  | { kind: 'ready'; balance: string; updatedAt?: number | null }
  | { kind: 'error' };

export type ActivityState =
  | { kind: 'loading' }
  | { kind: 'ready'; rows: ActivityRow[]; held: Operation | null }
  | { kind: 'error' };

export type ShowcaseProduct = 'pay' | 'card' | 'cards' | 'invest' | 'insurance' | 'credit';

export interface HomeScreenProps {
  firstName: string;
  balance: BalanceState;
  activity: ActivityState;
  hidden: boolean;
  protection: Protection;
  /** The last read failed for lack of connection (cached values stay on screen). */
  offline: boolean;
  refreshing: boolean;
  onRefresh: () => void;
  onToggleHidden: () => void;
  onRetry: () => void;
  onPix: () => void;
  onStatement: () => void;
  onOpenRow: (row: ActivityRow) => void;
  onOpenHeld: (operation: Operation) => void;
  onProtected: () => void;
  onShowcase: (product: ShowcaseProduct) => void;
}

const ACTIONS: {
  key: 'pix' | ShowcaseProduct;
  icon: IconName;
  label: 'home.actions.pix' | 'home.actions.pay' | 'home.actions.loan' | 'home.actions.card';
}[] = [
  { key: 'pix', icon: 'exchange', label: 'home.actions.pix' },
  { key: 'pay', icon: 'barcode', label: 'home.actions.pay' },
  { key: 'credit', icon: 'coins', label: 'home.actions.loan' },
  { key: 'card', icon: 'card', label: 'home.actions.card' },
];

const PRODUCTS: {
  key: ShowcaseProduct;
  icon: IconName;
  label: 'show.cards.title' | 'show.invest.title' | 'show.insurance.title' | 'home.actions.loan';
}[] = [
  { key: 'cards', icon: 'card', label: 'show.cards.title' },
  { key: 'invest', icon: 'coins', label: 'show.invest.title' },
  { key: 'insurance', icon: 'umbrella', label: 'show.insurance.title' },
  { key: 'credit', icon: 'coins', label: 'home.actions.loan' },
];

/**
 * HOME-01: balance → act (quick actions) → what needs attention (a held Pix) → reassurance
 * (ProtectedCard) → history → discovery (products). Reads only, no orchestrator event.
 */
export function HomeScreen(props: HomeScreenProps) {
  const { firstName, balance, activity, hidden, protection, offline } = props;
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  const amount = balance.kind === 'ready' ? formatBRL(balance.balance, locale) : null;
  const held = activity.kind === 'ready' ? activity.held : null;

  return (
    <Screen
      testID="home"
      edges={['top', 'left', 'right']}
      refreshControl={
        <RefreshControl
          refreshing={props.refreshing}
          onRefresh={props.onRefresh}
          tintColor={colors.accent}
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
          onPress={props.onToggleHidden}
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

      {offline ? <Banner variant="offline" title={t('common.offline.banner')} /> : null}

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
            <Button label={t('common.action.retry')} variant="secondary" onPress={props.onRetry} />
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
        {balance.kind === 'ready' && offline && balance.updatedAt ? (
          <Text variant="footnote" color="onHeroMuted">
            {t('home.balance.updated_at', { time: formatTime(balance.updatedAt, locale) })}
          </Text>
        ) : null}
        <Pressable
          accessibilityRole="button"
          onPress={props.onStatement}
          style={{ minHeight: layout.hitTargetMin, justifyContent: 'center' }}
          testID="open-statement"
        >
          <Text variant="label" color="onHero">
            {t('home.balance.statement')}
          </Text>
        </Pressable>
      </View>

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' }}>
        {ACTIONS.map((action) => {
          const moneyAction = action.key === 'pix';
          const disabled = moneyAction && offline;
          return (
            <Pressable
              key={action.key}
              accessibilityRole="button"
              accessibilityLabel={
                disabled
                  ? `${t(action.label)}, ${t('common.offline.needs_connection')}`
                  : t(action.label)
              }
              accessibilityState={{ disabled }}
              disabled={disabled}
              onPress={() => (action.key === 'pix' ? props.onPix() : props.onShowcase(action.key))}
              testID={`action-${action.key}`}
              style={{
                width: layout.hitTargetMin + space[6],
                alignItems: 'center',
                gap: space[2],
                opacity: disabled ? 0.4 : 1,
              }}
            >
              <View
                style={{
                  width: layout.buttonHeight,
                  height: layout.buttonHeight,
                  borderRadius: radius.pill,
                  backgroundColor: colors.accentBg,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <Icon name={action.icon} />
              </View>
              <Text variant="caption" align="center">
                {t(action.label)}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {held ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => props.onOpenHeld(held)}
          testID="held-card"
        >
          <Banner
            variant="warning"
            title={t('home.held.card', {
              amount: formatBRL(held.amount_brl, locale),
              name: held.details.recipient_name ?? '',
              deadline_time: held.review_deadline ? formatTime(held.review_deadline, locale) : '—',
            })}
          />
        </Pressable>
      ) : null}

      <Pressable accessibilityRole="button" onPress={props.onProtected} testID="protected-card">
        <Card>
          <View style={{ flexDirection: 'row', gap: space[3], alignItems: 'center' }}>
            <Icon name="shield" color={protection === 'attention' ? 'warning' : 'ok'} />
            <Text variant="bodyStrong" style={{ flex: 1 }}>
              {t(
                protection === 'ok'
                  ? 'home.protected.title.ok'
                  : protection === 'basic'
                    ? 'home.protected.title.basic'
                    : 'home.protected.title.attention',
              )}
            </Text>
          </View>
          <Text color="text2">
            {t(
              protection === 'ok'
                ? 'home.protected.body.ok'
                : protection === 'basic'
                  ? 'home.protected.body.basic'
                  : 'home.protected.body.attention',
            )}
          </Text>
          <Text variant="label" color="accent">
            {t('home.protected.link')}
          </Text>
        </Card>
      </Pressable>

      <View style={{ gap: space[2] }}>
        <View style={{ flexDirection: 'row', alignItems: 'center' }}>
          <Text variant="title3" accessibilityRole="header" style={{ flex: 1 }}>
            {t('home.activity.title')}
          </Text>
          <Button
            label={t('common.action.see_all')}
            variant="tertiary"
            onPress={props.onStatement}
          />
        </View>
        {activity.kind === 'loading' ? <Loading rows={3} /> : null}
        {activity.kind === 'error' ? (
          <Text color="text2" accessibilityRole="alert">
            {t('common.error.load')}
          </Text>
        ) : null}
        {activity.kind === 'ready' && activity.rows.length === 0 ? (
          <View style={{ gap: space[3] }} testID="activity-empty">
            <Text color="text2">{t('home.activity.empty')}</Text>
            <Button
              label={t('home.activity.empty_cta')}
              variant="secondary"
              onPress={props.onPix}
              disabled={offline}
            />
          </View>
        ) : null}
        {activity.kind === 'ready' && activity.rows.length > 0 ? (
          <ActivityList rows={activity.rows.slice(0, 5)} hidden={hidden} onOpen={props.onOpenRow} />
        ) : null}
      </View>

      <View style={{ gap: space[3] }}>
        <SectionTitle>{t('home.products.title')}</SectionTitle>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space[3] }}>
          {PRODUCTS.map((p) => (
            <Pressable
              key={p.key}
              accessibilityRole="button"
              accessibilityLabel={`${t(p.label)}, ${t('show.pill')}`}
              onPress={() => props.onShowcase(p.key)}
              testID={`product-${p.key}`}
              style={{ flexGrow: 1, flexBasis: '45%' }}
            >
              <Card>
                <Icon name={p.icon} />
                <Text variant="bodyStrong">{t(p.label)}</Text>
                <SoonPill />
              </Card>
            </Pressable>
          ))}
        </View>
      </View>
      <Text variant="footnote" color="muted">
        {t('common.synthetic.note')}
      </Text>
    </Screen>
  );
}
