import { useEffect, useState } from 'react';
import { View } from 'react-native';

import type { ErrorCopy } from '../../api/errors';
import type { Money, Recipient } from '../../api/types';
import { formatBRL } from '../../format/money';
import { useI18n } from '../../i18n/I18nProvider';
import type { Period } from '../../pix/period';
import { space } from '../../theme';
import { Banner, Button, Card, CloseButton, Icon, Screen, Text } from '../../ui';
import { KEY_TYPE_COPY } from './PixKeyScreen';

/** After this long a decision shows "Confirmando com segurança..." (components.md §8). */
export const DECIDING_AFTER_MS = 1000;
/** After this long it says it is slower than usual, and that money leaves only once. */
export const SLOW_AFTER_MS = 8000;

export type ReviewNotice =
  | { kind: 'none' }
  /** No answer yet: the retry resends the same Idempotency-Key, never a second Pix. */
  | { kind: 'unconfirmed' }
  | { kind: 'over_limit'; period: Period }
  | { kind: 'insufficient_funds' }
  | { kind: 'error'; error: ErrorCopy };

function Row({ label, value }: { label: string; value: string }) {
  return (
    <View style={{ flexDirection: 'row', gap: space[3] }}>
      <Text color="muted" style={{ width: '30%' }}>
        {label}
      </Text>
      <Text style={{ flex: 1 }}>{value}</Text>
    </View>
  );
}

/** PIX-12: the summary, the anti-scam line and "Enviar Pix" (one `pix` decision). */
export function PixReviewScreen({
  recipient,
  amount,
  busy,
  notice,
  onConfirm,
  onEdit,
  editLocked = false,
  onClose,
  onAdjustLimit,
}: {
  recipient: Recipient;
  amount: Money;
  busy: boolean;
  notice: ReviewNotice;
  onConfirm: () => void;
  onEdit: () => void;
  /** No answer yet for this draft's send: the amount and recipient cannot change. */
  editLocked?: boolean;
  onClose: () => void;
  onAdjustLimit: () => void;
}) {
  const { t, locale } = useI18n();
  const shown = formatBRL(amount, locale);
  const [stage, setStage] = useState<'none' | 'deciding' | 'slow'>('none');
  // A new decision starts with no progress line (state adjusted while rendering).
  const [wasBusy, setWasBusy] = useState(busy);
  if (wasBusy !== busy) {
    setWasBusy(busy);
    setStage('none');
  }
  useEffect(() => {
    if (!busy) return;
    const deciding = setTimeout(() => setStage('deciding'), DECIDING_AFTER_MS);
    const slow = setTimeout(() => setStage('slow'), SLOW_AFTER_MS);
    return () => {
      clearTimeout(deciding);
      clearTimeout(slow);
    };
  }, [busy]);

  const retry = notice.kind === 'unconfirmed';
  return (
    <Screen
      testID="pix-review"
      footer={
        <>
          <Button
            label={retry ? t('common.action.retry') : t('pix.review.cta')}
            hint={t('a11y.pix.confirm.hint')}
            onPress={onConfirm}
            loading={busy}
            testID="pix-confirm"
          />
          {stage !== 'none' ? (
            <Text
              variant="footnote"
              color="muted"
              align="center"
              accessibilityLiveRegion="polite"
              testID="review-progress"
            >
              {t(stage === 'slow' ? 'common.progress.slow' : 'common.progress.deciding')}
            </Text>
          ) : null}
        </>
      }
    >
      {/* Enabled while deciding (PM, QA 5.7b m1): closing cancels nothing, the send goes on. */}
      <CloseButton onPress={onClose} />
      <Text variant="title1" accessibilityRole="header">
        {t('pix.review.title')}
      </Text>
      {retry ? (
        <Banner
          variant="warning"
          title={t('pix.review.still_confirming')}
          alert
          testID="unconfirmed"
        />
      ) : null}
      {notice.kind === 'over_limit' ? (
        <View style={{ gap: space[1] }}>
          <Banner
            variant="warning"
            title={t(
              notice.period === 'night'
                ? 'pix.amount.over_limit_night'
                : 'pix.amount.over_limit_day',
            )}
            body={t('pix.denied.money_safe')}
            alert
          />
          <Button label={t('pix.amount.adjust_limit')} variant="tertiary" onPress={onAdjustLimit} />
        </View>
      ) : null}
      {notice.kind === 'insufficient_funds' ? (
        <Banner
          variant="danger"
          title={t('pix.amount.over_balance')}
          body={t('pix.denied.money_safe')}
          alert
        />
      ) : null}
      {notice.kind === 'error' ? (
        <Banner
          variant="danger"
          title={t(notice.error.title, notice.error.params)}
          body={notice.error.body ? t(notice.error.body) : undefined}
          alert
        />
      ) : null}
      <Card testID="pix-summary">
        <View
          accessible
          accessibilityLabel={t('a11y.pix.review_summary', { amount: shown, name: recipient.name })}
          style={{ flexDirection: 'row', alignItems: 'center' }}
        >
          <Text variant="amountL" style={{ flex: 1 }}>
            {shown}
          </Text>
        </View>
        <Button
          label={t('pix.review.edit')}
          variant="tertiary"
          onPress={onEdit}
          disabled={busy || editLocked}
        />
        <Row label={t('pix.review.label.to')} value={recipient.name} />
        <Row label={t('pix.review.label.cpf')} value={recipient.masked_document} />
        <Row label={t('pix.review.label.bank')} value={recipient.bank} />
        <Row
          label={t('pix.review.label.key')}
          value={`${t(KEY_TYPE_COPY[recipient.key_type])} ${recipient.masked_key}`}
        />
        <Row label={t('pix.review.label.when')} value={t('pix.review.when_now')} />
        <Row label={t('pix.review.label.fee')} value={t('pix.review.fee_free')} />
      </Card>
      <View style={{ flexDirection: 'row', gap: space[3] }}>
        <Icon name="shield" color="text2" />
        <Text color="text2" style={{ flex: 1 }}>
          {t('pix.review.scam_note')}
        </Text>
      </View>
    </Screen>
  );
}
