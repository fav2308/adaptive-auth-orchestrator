import { View } from 'react-native';

import type { Operation } from '../../api/types';
import { formatDateTime } from '../../format/date';
import { formatBRL } from '../../format/money';
import type { Translator } from '../../i18n';
import { useI18n } from '../../i18n/I18nProvider';
import { space, useTheme } from '../../theme';
import { Button, Card, CloseButton, Screen, Text } from '../../ui';
import { KEY_TYPE_COPY } from './PixKeyScreen';

/** A SYNTHETIC authentication code from the operation id (no real clearing house). */
export function authenticationOf(operationId: string): string {
  return operationId.replace(/-/g, '').slice(0, 20).toUpperCase();
}

/**
 * The text shared from a receipt: the "SIMULADO" watermark and the synthetic note come first
 * and last, so a forwarded receipt can never pass as a real one.
 */
export function receiptText(
  operation: Operation,
  t: Translator['t'],
  locale: Translator['locale'],
) {
  const d = operation.details;
  return [
    `${t('pix.receipt.watermark')} · ${t('pix.receipt.synthetic_note')}`,
    t('pix.receipt.title'),
    `${t('home.detail.amount')}: ${formatBRL(operation.amount_brl, locale)}`,
    `${t('pix.review.label.to')}: ${d.recipient_name ?? ''}`,
    `${t('pix.receipt.datetime')}: ${formatDateTime(operation.created_at, locale)}`,
    `${t('pix.receipt.id')}: ${operation.operation_id}`,
    `${t('pix.receipt.auth')}: ${authenticationOf(operation.operation_id)}`,
    `${t('pix.receipt.watermark')} · ${t('pix.receipt.synthetic_note')}`,
  ].join('\n');
}

function Row({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <View accessible accessibilityLabel={`${label}: ${value}`} style={{ gap: space[1] }}>
      <Text variant="footnote" color="muted">
        {label}
      </Text>
      <Text variant={mono ? 'mono' : 'body'}>{value}</Text>
    </View>
  );
}

/**
 * PIX-30: one scroll view of label/value pairs, a diagonal "SIMULADO" watermark across the card
 * and the synthetic note; sharing sends text with both burned in.
 */
export function PixReceiptScreen({
  operation,
  onCopyId,
  onShare,
  onClose,
}: {
  operation: Operation;
  onCopyId: () => void;
  onShare: () => void;
  onClose: () => void;
}) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  const d = operation.details;
  return (
    <Screen
      testID="pix-receipt"
      footer={
        <>
          <Button label={t('common.action.share')} onPress={onShare} />
          <Button label={t('common.action.copy')} variant="tertiary" onPress={onCopyId} />
        </>
      }
    >
      <CloseButton onPress={onClose} />
      <Text variant="title1" accessibilityRole="header">
        {t('pix.receipt.title')}
      </Text>
      <Card style={{ overflow: 'hidden' }} testID="receipt-card">
        <View
          pointerEvents="none"
          accessible
          accessibilityLabel={t('a11y.pix.receipt_watermark')}
          testID="receipt-watermark"
          style={{
            position: 'absolute',
            top: '40%',
            left: -space[8],
            right: -space[8],
            alignItems: 'center',
            transform: [{ rotate: '-30deg' }],
            opacity: 0.08,
          }}
        >
          <Text variant="display" style={{ color: colors.synthetic }}>
            {t('pix.receipt.watermark')}
          </Text>
        </View>
        <Row label={t('home.detail.amount')} value={formatBRL(operation.amount_brl, locale)} />
        <Row label={t('pix.review.label.to')} value={d.recipient_name ?? ''} />
        {d.recipient_key_type && d.recipient_masked_key ? (
          <Row
            label={t('pix.review.label.key')}
            value={`${t(KEY_TYPE_COPY[d.recipient_key_type])} ${d.recipient_masked_key}`}
          />
        ) : null}
        {d.recipient_bank ? (
          <Row label={t('pix.review.label.bank')} value={d.recipient_bank} />
        ) : null}
        <Row
          label={t('pix.receipt.datetime')}
          value={formatDateTime(operation.created_at, locale)}
        />
        <Row label={t('pix.receipt.id')} value={operation.operation_id} mono />
        <Row label={t('pix.receipt.auth')} value={authenticationOf(operation.operation_id)} mono />
      </Card>
      <Text variant="footnote" color="synthetic" testID="receipt-note">
        {t('pix.receipt.synthetic_note')}
      </Text>
    </Screen>
  );
}
