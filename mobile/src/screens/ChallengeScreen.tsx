import { useEffect, useState } from 'react';
import { Alert, Pressable, View } from 'react-native';

import type { ErrorCopy } from '../api/errors';
import type { Challenge } from '../api/types';
import type { Origin } from '../flow/authFlow';
import { useI18n } from '../i18n/I18nProvider';
import { whyKey, type CopyKey } from '../i18n';
import { demo as demoTokens, layout, radius, space, useTheme } from '../theme';
import {
  Banner,
  Button,
  DemoNote,
  DemoText,
  Icon,
  OtpInput,
  PinPad,
  Screen,
  Shake,
  Text,
} from '../ui';

export const RESEND_COOLDOWN_S = 30;

export type FactorKind = 'otp' | 'face' | 'selfie' | 'password' | 'unknown';

export function factorKind(factor: string): FactorKind {
  if (factor === 'otp_sms' || factor === 'otp_whatsapp') return 'otp';
  if (factor === 'face_biometrics') return 'face';
  if (factor === 'face_bureau_match' || factor === 'face_bureau') return 'selfie';
  if (factor === 'transactional_password') return 'password';
  return 'unknown';
}

const SWITCH_COPY: Record<string, CopyKey> = {
  send_failed: 'chal.switch.send_failed',
  sim: 'chal.switch.sim',
  otp_suspended: 'chal.switch.otp_suspended',
};

/** Login and binding (auth flow) or a Pix (PIX-22). */
export type ChallengeOrigin = Origin | 'pix';

export interface ChallengeScreenProps {
  challenge: Challenge;
  origin: ChallengeOrigin;
  /** PIX-22: "Pix de R$ 1.250,00 para João S.", so the person knows what they confirm. */
  context?: string;
  /** The last call got no answer or the bank could not relay it: resend it (same key). */
  onRetry?: () => void;
  /** Synthetic capture references from GET /v1/demo; null outside demo mode. */
  demoCaptures: string[] | null;
  busy: boolean;
  /** The OTP is being sent. */
  sending: boolean;
  /** The last answer was wrong (attempts left are in the challenge). */
  wrong: boolean;
  error: ErrorCopy | null;
  /** Changes on every (re)send, restarting the 30 s resend cooldown. */
  dispatchNonce: number;
  onSubmit: (answer: string) => void;
  onResend: () => void;
  onCancel: () => void;
}

/** The shared step-up shell (components.md §6, challenges.md CHL-01/02/03/04/05). */
export function ChallengeScreen(props: ChallengeScreenProps) {
  const { challenge, busy, error, onCancel, origin, context, onRetry } = props;
  const { t } = useI18n();
  const { colors } = useTheme();
  const [whyOpen, setWhyOpen] = useState(false);
  const kind = factorKind(challenge.factor);
  const switchKey = challenge.switch_reason ? SWITCH_COPY[challenge.switch_reason] : undefined;

  const askCancel = () => {
    Alert.alert(
      t('chal.cancel.title'),
      t(
        origin === 'pix'
          ? 'chal.cancel.body.pix'
          : origin === 'binding'
            ? 'chal.cancel.body.change'
            : 'chal.cancel.body.login',
      ),
      [
        { text: t('chal.cancel.keep'), style: 'cancel' },
        { text: t('chal.cancel.confirm'), style: 'destructive', onPress: onCancel },
      ],
    );
  };

  const title: CopyKey = {
    otp: 'chal.otp.title',
    face: 'chal.face.title',
    selfie: 'chal.selfie.title',
    password: 'chal.password.title',
    unknown: 'common.error.generic.title',
  }[kind] as CopyKey;

  return (
    <Screen testID="challenge">
      <View style={{ flexDirection: 'row', justifyContent: 'flex-start' }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={t('a11y.common.close')}
          onPress={askCancel}
          disabled={busy}
          hitSlop={space[3]}
          style={{
            minWidth: layout.hitTargetMin,
            minHeight: layout.hitTargetMin,
            justifyContent: 'center',
          }}
        >
          <Icon name="close" color="text" />
        </Pressable>
      </View>

      {context ? (
        <View
          testID="challenge-context"
          style={{
            padding: space[3],
            borderRadius: radius.sm,
            borderWidth: 1,
            borderColor: colors.accentBorder,
            backgroundColor: colors.accentBg,
            gap: space[1],
          }}
        >
          <Text variant="label" color="accent">
            {t('pix.challenge.title')}
          </Text>
          <Text color="accent">{context}</Text>
        </View>
      ) : null}
      <Icon name={kind === 'otp' ? 'message' : kind === 'password' ? 'shield' : 'face'} size={40} />
      <Text variant="title2" accessibilityRole="header">
        {t(title)}
      </Text>
      <Text color="text2" testID="challenge-why">
        {t(whyKey(challenge.why_category, { pix: origin === 'pix' }))}
      </Text>
      {kind === 'selfie' ? <Text color="text2">{t('chal.selfie.body')}</Text> : null}
      {switchKey ? <Banner variant="info" title={t(switchKey)} /> : null}

      {error ? (
        <Banner
          variant="danger"
          title={t(error.title, error.params)}
          body={error.body ? t(error.body) : undefined}
          alert
        />
      ) : null}
      {error && onRetry ? (
        <Button
          label={t('common.action.retry')}
          variant="secondary"
          onPress={onRetry}
          loading={busy}
        />
      ) : null}

      {kind === 'otp' ? <OtpArea {...props} /> : null}
      {kind === 'face' || kind === 'selfie' ? <FaceArea {...props} /> : null}
      {kind === 'password' ? <PasswordArea {...props} /> : null}

      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: whyOpen }}
        onPress={() => setWhyOpen((open) => !open)}
        style={{ minHeight: layout.hitTargetMin, justifyContent: 'center' }}
      >
        <Text variant="label" color="accent">
          {t('chal.why_sheet.title')}
        </Text>
      </Pressable>
      {whyOpen ? (
        <View style={{ gap: space[2] }} testID="why-sheet">
          <Text color="text2">{t('chal.why_sheet.body')}</Text>
          <Text variant="bodyStrong">{t('chal.why_sheet.this_time')}</Text>
          <Text color="text2">{t(whyKey(challenge.why_category, { pix: origin === 'pix' }))}</Text>
        </View>
      ) : null}
    </Screen>
  );
}

/** "Reenviar em 0:30", then the resend link. Remount (new `key`) to restart it. */
function ResendCountdown({ busy, onResend }: { busy: boolean; onResend: () => void }) {
  const { t } = useI18n();
  const [left, setLeft] = useState(RESEND_COOLDOWN_S);
  useEffect(() => {
    const timer = setInterval(() => setLeft((s) => (s <= 1 ? 0 : s - 1)), 1000);
    return () => clearInterval(timer);
  }, []);
  if (left > 0) {
    return (
      <Text variant="footnote" color="muted">
        {t('chal.otp.resend_in', { time: `0:${String(left).padStart(2, '0')}` })}
      </Text>
    );
  }
  return (
    <Button label={t('chal.otp.resend')} variant="tertiary" onPress={onResend} disabled={busy} />
  );
}

function OtpArea({
  challenge,
  busy,
  sending,
  wrong,
  dispatchNonce,
  onSubmit,
  onResend,
}: ChallengeScreenProps) {
  const { t } = useI18n();
  const [code, setCode] = useState('');
  // A wrong answer comes back with fewer attempts: clear the boxes (state adjusted while
  // rendering, as React recommends, rather than in an effect).
  const [attemptsSeen, setAttemptsSeen] = useState(challenge.remaining_attempts);
  if (attemptsSeen !== challenge.remaining_attempts) {
    setAttemptsSeen(challenge.remaining_attempts);
    if (wrong) setCode('');
  }

  if (sending || !challenge.dispatched) {
    return (
      <Text color="muted" accessibilityLiveRegion="polite">
        {t('chal.otp.sending')}
      </Text>
    );
  }
  const submit = (value: string) => {
    if (value.length === 6 && !busy) onSubmit(value);
  };
  return (
    <View style={{ gap: space[4] }}>
      {challenge.masked_phone ? (
        <Text color="text2" testID="otp-channel">
          {t(
            challenge.factor === 'otp_whatsapp'
              ? 'chal.otp.channel.whatsapp'
              : 'chal.otp.channel.sms',
            {
              masked_phone: challenge.masked_phone,
            },
          )}
        </Text>
      ) : null}
      {challenge.demo_otp_code ? (
        <DemoNote testID="demo-otp">
          <DemoText>{t('onb.phone.demo_banner', { code: challenge.demo_otp_code })}</DemoText>
        </DemoNote>
      ) : null}
      <Shake trigger={wrongTrigger(wrong, challenge)}>
        <OtpInput
          value={code}
          onChange={(value) => {
            setCode(value);
            submit(value);
          }}
          disabled={busy}
          error={wrong}
        />
      </Shake>
      {wrong && challenge.remaining_attempts !== null ? (
        <Text color="danger" accessibilityLiveRegion="assertive">
          {t('chal.otp.wrong', { n: challenge.remaining_attempts })}
        </Text>
      ) : null}
      {busy ? (
        <Text variant="footnote" color="muted" accessibilityLiveRegion="polite">
          {t('chal.otp.verifying')}
        </Text>
      ) : null}
      <Button
        label={t('chal.otp.confirm')}
        onPress={() => submit(code)}
        disabled={code.length !== 6}
        loading={busy}
      />
      <ResendCountdown key={dispatchNonce} busy={busy} onResend={onResend} />
      <Text variant="footnote" color="text2">
        {t('chal.otp.never_share')}
      </Text>
    </View>
  );
}

/**
 * A value that changes with each wrong answer (the attempts left go down), so the shake and the
 * error haptic run once per wrong answer; 0 when the last answer was not wrong.
 */
export function wrongTrigger(wrong: boolean, challenge: Challenge): number {
  return wrong ? 1000 - (challenge.remaining_attempts ?? 0) : 0;
}

/**
 * The synthetic captures that fit this factor: the bureau selfie (`face_bureau_match`) takes
 * `capture-demo-bureau-*`, the 1:1 face check (`face_biometrics`) takes the others.
 */
export function capturesFor(factor: string, captures: readonly string[]): string[] {
  const bureau = factorKind(factor) === 'selfie';
  return captures.filter((id) => id.includes('bureau') === bureau);
}

function FaceArea({ challenge, demoCaptures, busy, wrong, onSubmit }: ChallengeScreenProps) {
  const { t } = useI18n();
  const [capture, setCapture] = useState<string | null>(null);
  const captures = demoCaptures ? capturesFor(challenge.factor, demoCaptures) : null;
  return (
    <View style={{ gap: space[4] }}>
      <Text color="text2">{t('chal.face.tips')}</Text>
      {wrong ? (
        <Text color="danger" accessibilityLiveRegion="assertive">
          {t('chal.face.retry')}
        </Text>
      ) : null}
      {captures && captures.length > 0 ? (
        <DemoNote testID="demo-captures">
          <View accessibilityRole="radiogroup" style={{ gap: space[2] }}>
            {captures.map((id) => {
              const checked = capture === id;
              return (
                <Pressable
                  key={id}
                  accessibilityRole="radio"
                  accessibilityState={{ checked }}
                  accessibilityLabel={id}
                  onPress={() => setCapture(id)}
                  style={{
                    minHeight: layout.hitTargetMin,
                    justifyContent: 'center',
                    paddingHorizontal: space[3],
                    borderRadius: radius.xs,
                    borderWidth: 1,
                    borderColor: checked ? demoTokens.accent : demoTokens.border,
                    backgroundColor: checked ? demoTokens.surface : demoTokens.bg,
                  }}
                >
                  <DemoText muted={!checked}>{`${checked ? '(•)' : '( )'} ${id}`}</DemoText>
                </Pressable>
              );
            })}
          </View>
        </DemoNote>
      ) : (
        <Banner
          variant="offline"
          title={t('common.error.generic.title')}
          body={t('common.error.generic.body')}
        />
      )}
      {busy ? (
        <Text variant="footnote" color="muted" accessibilityLiveRegion="polite">
          {t('chal.face.processing')}
        </Text>
      ) : null}
      <Button
        label={t('chal.face.capture')}
        onPress={() => capture && onSubmit(capture)}
        disabled={capture === null}
        loading={busy}
      />
      <Text variant="footnote" color="muted">
        {t('chal.face.privacy')}
      </Text>
    </View>
  );
}

function PasswordArea({ challenge, busy, wrong, onSubmit }: ChallengeScreenProps) {
  const { t } = useI18n();
  return (
    <View style={{ gap: space[4] }}>
      {wrong && challenge.remaining_attempts !== null ? (
        <Text color="danger" accessibilityLiveRegion="assertive">
          {t('chal.password.wrong', { n: challenge.remaining_attempts })}
        </Text>
      ) : null}
      <Shake trigger={wrongTrigger(wrong, challenge)}>
        <PinPad
          key={challenge.remaining_attempts ?? 'first'}
          onComplete={onSubmit}
          disabled={busy}
        />
      </Shake>
      {busy ? (
        <Text variant="footnote" color="muted" accessibilityLiveRegion="polite">
          {t('chal.password.verifying')}
        </Text>
      ) : null}
    </View>
  );
}
