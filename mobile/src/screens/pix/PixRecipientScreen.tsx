import type { Recipient } from '../../api/types';
import { useI18n } from '../../i18n/I18nProvider';
import { BackButton, Button, Pill, Screen, Text } from '../../ui';
import { RecipientCard } from './RecipientCard';

/** PIX-03: recognise who receives the money before typing an amount. */
export function PixRecipientScreen({
  recipient,
  firstTime,
  onConfirm,
  onNotThem,
}: {
  recipient: Recipient;
  firstTime: boolean;
  onConfirm: () => void;
  onNotThem: () => void;
}) {
  const { t } = useI18n();
  return (
    <Screen
      testID="pix-recipient"
      footer={
        <>
          <Button label={t('pix.recipient.confirm')} onPress={onConfirm} />
          <Button label={t('pix.recipient.not_them')} variant="tertiary" onPress={onNotThem} />
        </>
      }
    >
      <BackButton onPress={onNotThem} />
      <Text variant="title1" accessibilityRole="header">
        {t('pix.recipient.title')}
      </Text>
      <RecipientCard recipient={recipient} />
      {firstTime ? <Pill label={t('pix.recipient.first_time')} /> : null}
    </Screen>
  );
}
