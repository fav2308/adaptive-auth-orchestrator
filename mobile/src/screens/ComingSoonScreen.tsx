import { useI18n } from '../i18n/I18nProvider';
import { Button, Screen, Text } from '../ui';

/** components.md §11 "em breve": what is not built in this step (onboarding is 5.6/5.7). */
export function ComingSoonScreen({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  return (
    <Screen
      testID="coming-soon"
      footer={<Button label={t('show.coming_soon.ok')} onPress={onClose} />}
    >
      <Text variant="title2" accessibilityRole="header">
        {t('show.coming_soon.title')}
      </Text>
      <Text color="text2">{t('show.coming_soon.body')}</Text>
    </Screen>
  );
}
