import { useEffect } from 'react';
import { View } from 'react-native';

import type { PixDeniedVariant } from '../../flow/pixFlow';
import type { CopyKey } from '../../i18n';
import { useI18n } from '../../i18n/I18nProvider';
import type { Period } from '../../pix/period';
import { radius, space, useTheme } from '../../theme';
import { Button, CloseButton, haptic, Icon, Screen, Text } from '../../ui';

interface VariantCopy {
  title: CopyKey;
  body: CopyKey | null;
  /** Variant B is not the person's fault and not an alarm: no red, no haptic. */
  calm: boolean;
  retry: boolean;
  notMe: boolean;
  /** "Seu dinheiro continua na sua conta." as its own line (the floor body already says it). */
  moneySafe: boolean;
}

export function variantCopy(variant: PixDeniedVariant, period: Period): VariantCopy {
  switch (variant) {
    case 'a':
      return {
        title: 'pix.denied.a.title',
        body: 'pix.denied.a.body',
        calm: false,
        retry: false,
        notMe: true,
        moneySafe: true,
      };
    case 'b':
      return {
        title: 'pix.denied.b.title',
        body: 'pix.denied.b.body',
        calm: true,
        retry: true,
        notMe: false,
        moneySafe: true,
      };
    case 'c':
      return {
        title: 'pix.denied.c.title',
        body: 'pix.denied.c.body',
        calm: false,
        retry: true,
        notMe: true,
        moneySafe: true,
      };
    case 'd':
      return {
        title: 'pix.denied.d.title',
        body: 'pix.denied.d.body',
        calm: true,
        retry: true,
        notMe: false,
        moneySafe: true,
      };
    case 'floor':
      // Routine, not the person's fault: calm, no retry (the floor would deny it again), no
      // "Não fui eu"; the body says the money stayed and points to "fale com a gente".
      return {
        title: 'pix.denied.floor.title',
        body: 'pix.denied.floor.body',
        calm: true,
        retry: false,
        notMe: false,
        moneySafe: false,
      };
    case 'limit':
      return {
        title: 'pix.denied.c.title',
        body: period === 'night' ? 'pix.amount.over_limit_night' : 'pix.amount.over_limit_day',
        calm: true,
        retry: false,
        notMe: false,
        moneySafe: true,
      };
    case 'funds':
      return {
        title: 'pix.denied.c.title',
        body: 'pix.amount.over_balance',
        calm: true,
        retry: false,
        notMe: false,
        moneySafe: true,
      };
  }
}

/**
 * PIX-24 (on CHL-20): always "Seu dinheiro continua na sua conta." (in the floor variant, inside
 * its body), a safe next step, no reason code and no "fraude". Variants by what happened
 * (pixFlow `deniedVariant`).
 */
export function PixDeniedScreen({
  variant,
  period,
  onRetry,
  onHome,
  onTalk,
  onNotMe,
  onAdjustLimit,
}: {
  variant: PixDeniedVariant;
  period: Period;
  onRetry: () => void;
  onHome: () => void;
  onTalk: () => void;
  onNotMe: () => void;
  onAdjustLimit: () => void;
}) {
  const { colors } = useTheme();
  const { t } = useI18n();
  const copy = variantCopy(variant, period);
  useEffect(() => {
    if (!copy.calm) haptic('error');
  }, [copy.calm]);
  return (
    <Screen
      testID={`pix-denied-${variant}`}
      footer={
        <>
          {copy.retry ? <Button label={t('common.action.retry')} onPress={onRetry} /> : null}
          {variant === 'limit' ? (
            <Button label={t('pix.amount.adjust_limit')} onPress={onAdjustLimit} />
          ) : null}
          <Button
            label={t('common.action.back_home')}
            variant={copy.retry || variant === 'limit' ? 'secondary' : 'primary'}
            onPress={onHome}
          />
          {variant !== 'b' ? (
            <Button label={t('common.action.talk_to_us')} variant="tertiary" onPress={onTalk} />
          ) : null}
          {copy.notMe ? (
            <Button label={t('chal.denied.not_me')} variant="tertiary" onPress={onNotMe} />
          ) : null}
        </>
      }
    >
      <CloseButton onPress={onHome} />
      <View
        style={{
          alignSelf: 'flex-start',
          padding: space[4],
          borderRadius: radius.pill,
          backgroundColor: copy.calm ? colors.surface2 : colors.dangerBg,
        }}
      >
        <Icon name="shield" color={copy.calm ? 'muted' : 'danger'} size={32} />
      </View>
      <Text variant="title2" accessibilityRole="header" accessibilityLiveRegion="assertive">
        {t(copy.title)}
      </Text>
      {copy.body ? <Text color="text2">{t(copy.body)}</Text> : null}
      {copy.moneySafe ? (
        <Text variant="bodyStrong" testID="money-safe">
          {t('pix.denied.money_safe')}
        </Text>
      ) : null}
      {variant === 'a' ? (
        <View style={{ gap: space[2] }}>
          <Text color="text2">{t('pix.denied.a.scam_hint')}</Text>
          <Text variant="label" color="accent">
            {t('pix.denied.a.help_now')}
          </Text>
        </View>
      ) : null}
    </Screen>
  );
}
