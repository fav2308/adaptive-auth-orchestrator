import { View } from 'react-native';

import type { Money, PixLimits } from '../../api/types';
import { formatBRL, toCents } from '../../format/money';
import { useI18n } from '../../i18n/I18nProvider';
import { NEW_ACCOUNT_REVIEW_CENTS, reviewMinutes, type Period } from '../../pix/period';
import type { CadenceCapture } from '../../signals/SignalsContext';
import { space } from '../../theme';
import {
  AmountInput,
  BackButton,
  Banner,
  Button,
  digitsToMoney,
  Pill,
  Screen,
  SoonPill,
  Text,
} from '../../ui';

export type AmountNotice = 'over_balance' | 'over_limit' | 'new_account_review';

/**
 * PIX-11, the inline notices under the amount: over the balance (blocks), over the person's
 * own Pix limit of this period (blocks), and the new-account review rule (informs, Q-P1: told
 * before sending so the hold is never a surprise). The high-value check is never announced.
 */
export function amountNotices(input: {
  cents: number;
  balance: Money | null;
  limits: PixLimits | null;
  period: Period;
  sentLast24hCents: number;
}): AmountNotice[] {
  const notices: AmountNotice[] = [];
  if (input.cents <= 0) return notices;
  if (input.balance !== null && input.cents > toCents(input.balance)) notices.push('over_balance');
  const limit = input.limits?.[input.period];
  if (limit && input.cents > toCents(limit.per_pix_brl)) notices.push('over_limit');
  if (input.sentLast24hCents + input.cents > NEW_ACCOUNT_REVIEW_CENTS) {
    notices.push('new_account_review');
  }
  return notices;
}

/** PIX-10: cents-first amount, the balance, the notices; typing cadence on `pix_amount`. */
export function PixAmountScreen({
  recipientName,
  digits,
  onDigits,
  capture,
  balance,
  limits,
  period,
  sentLast24hCents,
  onContinue,
  onBack,
  onAdjustLimit,
  onSchedule,
}: {
  recipientName: string;
  digits: string;
  onDigits: (digits: string) => void;
  capture: CadenceCapture;
  balance: Money | null;
  limits: PixLimits | null;
  period: Period;
  sentLast24hCents: number;
  onContinue: () => void;
  onBack: () => void;
  onAdjustLimit: () => void;
  onSchedule: () => void;
}) {
  const { t, locale } = useI18n();
  const cents = toCents(digitsToMoney(digits));
  const notices = amountNotices({ cents, balance, limits, period, sentLast24hCents });
  const blocked = cents <= 0 || notices.includes('over_balance') || notices.includes('over_limit');
  return (
    <Screen
      testID="pix-amount"
      footer={
        <>
          <Button label={t('common.action.continue')} onPress={onContinue} disabled={blocked} />
          <View
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              justifyContent: 'center',
              gap: space[2],
            }}
          >
            <Button label={t('pix.amount.schedule')} variant="tertiary" onPress={onSchedule} />
            <SoonPill />
          </View>
        </>
      }
    >
      <BackButton onPress={onBack} />
      <Pill variant="info" label={t('pix.amount.to', { name: recipientName })} />
      <Text variant="title2" accessibilityRole="header">
        {t('pix.amount.title')}
      </Text>
      <AmountInput digits={digits} onChange={onDigits} capture={capture} />
      {balance !== null ? (
        <Text variant="footnote" color="muted" align="center" testID="available">
          {t('pix.amount.available', { balance: formatBRL(balance, locale) })}
        </Text>
      ) : null}
      {notices.includes('over_balance') ? (
        <Banner
          variant="danger"
          title={t('pix.amount.over_balance')}
          testID="notice-over-balance"
        />
      ) : null}
      {notices.includes('over_limit') ? (
        <View style={{ gap: space[1] }}>
          <Banner
            variant="warning"
            title={t(
              period === 'night' ? 'pix.amount.over_limit_night' : 'pix.amount.over_limit_day',
            )}
            testID="notice-over-limit"
          />
          <Button label={t('pix.amount.adjust_limit')} variant="tertiary" onPress={onAdjustLimit} />
        </View>
      ) : null}
      {notices.includes('new_account_review') ? (
        <Banner
          variant="info"
          title={t('pix.amount.new_account_review', { minutes: reviewMinutes(period) })}
          testID="notice-new-account"
        />
      ) : null}
    </Screen>
  );
}
