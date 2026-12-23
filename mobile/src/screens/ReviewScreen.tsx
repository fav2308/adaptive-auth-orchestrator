import { useI18n } from '../i18n/I18nProvider';
import { Button, Icon, Screen, Text } from '../ui';

/** CHL-22 "Vamos analisar": the decision went to manual review. Nothing was opened or bound. */
export function ReviewScreen({ onBack }: { onBack: () => void }) {
  const { t } = useI18n();
  return (
    <Screen testID="review" footer={<Button label={t('common.action.back')} onPress={onBack} />}>
      <Icon name="shield" color="warning" size={40} />
      <Text variant="title2" accessibilityRole="header">
        {t('chal.review.title')}
      </Text>
      <Text color="text2">{t('chal.review.body')}</Text>
    </Screen>
  );
}
