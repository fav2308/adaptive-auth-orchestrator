import { useEffect, useRef } from 'react';
import { AccessibilityInfo, View } from 'react-native';

import type { Operation, WhyCategory } from '../../api/types';
import { formatTime } from '../../format/date';
import { formatBRL } from '../../format/money';
import { whyKey } from '../../i18n';
import { useI18n } from '../../i18n/I18nProvider';
import { radius, space, useTheme } from '../../theme';
import { Banner, Button, Card, CloseButton, Icon, Screen, SoonPill, Text } from '../../ui';

/** Whole minutes left until the deadline (never negative), or null without a deadline. */
export function minutesLeft(deadline: string | null | undefined, now: number): number | null {
  if (!deadline) return null;
  const ms = Date.parse(deadline) - now;
  if (Number.isNaN(ms)) return null;
  return Math.max(0, Math.ceil(ms / 60000));
}

/** The screen reader is told only at these marks (and at the result), never every minute. */
export const ANNOUNCE_AT = [10, 5] as const;

/**
 * PIX-25: absolute time first ("Resposta até 14:52"), relative second; the amount "reservado
 * do seu saldo". No time limit for the person: the deadline is the bank's.
 */
export function PixHeldScreen({
  operation,
  why,
  now,
  offline,
  gone = false,
  onHome,
  onCancel,
}: {
  operation: Operation;
  why: WhyCategory | null;
  now: number;
  offline: boolean;
  /** The bank no longer finds this Pix (404): its state is unknown, never "em análise". */
  gone?: boolean;
  onHome: () => void;
  onCancel: () => void;
}) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  const deadline = operation.review_deadline ?? null;
  const left = minutesLeft(deadline, now);
  const total = Math.max(
    1,
    deadline ? Math.ceil((Date.parse(deadline) - Date.parse(operation.created_at)) / 60000) : 1,
  );
  const progress = left === null ? 0 : Math.min(1, Math.max(0, 1 - left / total));
  const amount = formatBRL(operation.amount_brl, locale);

  const announced = useRef<number | null>(null);
  useEffect(() => {
    if (left === null) return;
    const mark = ANNOUNCE_AT.find((m) => left <= m && left > m - 1);
    if (mark !== undefined && announced.current !== mark) {
      announced.current = mark;
      AccessibilityInfo.announceForAccessibility(t('a11y.pix.held_remaining', { minutes: left }));
    }
  }, [left, t]);

  if (gone) {
    return (
      <Screen
        testID="pix-held-unknown"
        footer={<Button label={t('common.action.back_home')} onPress={onHome} />}
      >
        <CloseButton onPress={onHome} />
        <Icon name="alert" color="warning" size={40} />
        <Text variant="title1" accessibilityRole="header">
          {t('common.error.generic.title')}
        </Text>
        <Text color="text2">{t('common.error.generic.body')}</Text>
      </Screen>
    );
  }

  return (
    <Screen
      testID="pix-held"
      footer={
        <>
          <Button label={t('common.action.back_home')} onPress={onHome} />
          <View
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              justifyContent: 'center',
              gap: space[2],
            }}
          >
            <Button label={t('pix.held.cancel')} variant="tertiary" onPress={onCancel} />
            <SoonPill />
          </View>
        </>
      }
    >
      <CloseButton onPress={onHome} />
      <Icon name="clock" color="warning" size={40} />
      <Text variant="title1" accessibilityRole="header">
        {t('pix.held.title')}
      </Text>
      {why ? <Text color="text2">{t(whyKey(why))}</Text> : null}
      {offline ? <Banner variant="offline" title={t('pix.held.offline')} /> : null}
      <Card>
        <Text variant="title3" color="warning" testID="held-deadline">
          {t('pix.held.deadline', {
            deadline_time: deadline ? formatTime(deadline, locale) : '—',
          })}
        </Text>
        <View
          accessible={false}
          style={{ height: space[2], borderRadius: radius.pill, backgroundColor: colors.surface2 }}
        >
          <View
            style={{
              height: space[2],
              width: `${Math.round(progress * 100)}%`,
              borderRadius: radius.pill,
              backgroundColor: colors.muted,
            }}
          />
        </View>
        {left !== null ? (
          <Text variant="footnote" color="muted" testID="held-remaining">
            {t('pix.held.remaining', { minutes: left })}
          </Text>
        ) : null}
      </Card>
      <View style={{ gap: space[2] }}>
        <Text color="text2">
          {`●  ${t('pix.held.step.received', { time: formatTime(operation.created_at, locale) })}`}
        </Text>
        <Text variant="bodyStrong">{`●  ${t('pix.held.step.reviewing')}`}</Text>
        <Text color="muted">{`○  ${t('pix.held.step.result')}`}</Text>
      </View>
      <Text
        variant="bodyStrong"
        accessibilityLabel={t('pix.held.reserved', {
          amount,
          name: operation.details.recipient_name ?? '',
        })}
        testID="held-reserved"
      >
        {t('pix.held.reserved', { amount, name: operation.details.recipient_name ?? '' })}
      </Text>
      <Text color="text2">{t('pix.held.reserved_note')}</Text>
      <Text variant="footnote" color="muted">
        {t('pix.held.notify')}
      </Text>
    </Screen>
  );
}
