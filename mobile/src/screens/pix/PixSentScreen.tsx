import { useEffect } from 'react';
import { View } from 'react-native';

import type { Operation } from '../../api/types';
import { formatTime } from '../../format/date';
import { formatBRL } from '../../format/money';
import { useI18n } from '../../i18n/I18nProvider';
import { radius, space, useTheme } from '../../theme';
import { Button, CloseButton, haptic, Icon, Screen, Text } from '../../ui';

/** PIX-21: sent (or released after a review); no back gesture, close goes Home. */
export function PixSentScreen({
  operation,
  released,
  onReceipt,
  onAnother,
  onHome,
}: {
  operation: Operation;
  released: boolean;
  onReceipt: () => void;
  onAnother: () => void;
  onHome: () => void;
}) {
  const { colors } = useTheme();
  const { t, locale } = useI18n();
  useEffect(() => haptic('success'), []);
  const amount = formatBRL(operation.amount_brl, locale);
  return (
    <Screen
      testID="pix-sent"
      footer={
        <>
          <Button label={t('pix.sent.receipt')} onPress={onReceipt} />
          <Button label={t('pix.sent.another')} variant="secondary" onPress={onAnother} />
          <Button label={t('common.action.back_home')} variant="tertiary" onPress={onHome} />
        </>
      }
    >
      <CloseButton onPress={onHome} />
      <View
        style={{
          alignSelf: 'flex-start',
          padding: space[4],
          borderRadius: radius.pill,
          backgroundColor: colors.okBg,
        }}
      >
        <Icon name="check" color="ok" size={32} />
      </View>
      <Text variant="title1" accessibilityRole="header" accessibilityLiveRegion="assertive">
        {t('pix.sent.title')}
      </Text>
      <Text
        variant="amountL"
        accessibilityLabel={t('a11y.pix.amount_value', { amount })}
        testID="sent-amount"
      >
        {amount}
      </Text>
      <Text color="text2">
        {t('pix.amount.to', { name: operation.details.recipient_name ?? '' })}
      </Text>
      <Text color="text2">
        {t('pix.sent.at', { time: formatTime(operation.created_at, locale) })}
      </Text>
      {released ? (
        <Text color="text2" testID="released-note">
          {operation.released_at
            ? t('pix.sent.released_note', { time: formatTime(operation.released_at, locale) })
            : // No release time from the bank: never a made-up one (QA 5.7 m6, 5.7 Q10).
              t('pix.held.released_note')}
        </Text>
      ) : null}
    </Screen>
  );
}
