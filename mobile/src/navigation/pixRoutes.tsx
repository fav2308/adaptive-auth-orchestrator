/**
 * Routes of the Pix flow (pix.md) and the statement: they connect the prop-driven screens to
 * `PixFlow`, the bank client and navigation.
 */
import { useFocusEffect } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import * as Clipboard from 'expo-clipboard';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, AppState, Share } from 'react-native';

import { describeError, type ErrorCopy } from '../api/errors';
import type { Challenge, Money, PixLimits } from '../api/types';
import { STORE_KEYS } from '../device/credential';
import { useServices } from '../flow/AppServices';
import { HeldPoller } from '../flow/heldPoller';
import { finalOutcome, type PixOutcome } from '../flow/pixFlow';
import { formatBRL } from '../format/money';
import { useI18n } from '../i18n/I18nProvider';
import {
  activityRows,
  pixOutLast24hCents,
  type ActivityFilter,
  type ActivityRow,
} from '../pix/activity';
import { periodAt } from '../pix/period';
import { ChallengeScreen, factorKind } from '../screens/ChallengeScreen';
import { PixAmountScreen } from '../screens/pix/PixAmountScreen';
import { PixDeniedScreen } from '../screens/pix/PixDeniedScreen';
import { PixHeldScreen } from '../screens/pix/PixHeldScreen';
import { PixKeyScreen, type KeyLookupState } from '../screens/pix/PixKeyScreen';
import { PixReceiptScreen, receiptText } from '../screens/pix/PixReceiptScreen';
import { PixRecipientScreen } from '../screens/pix/PixRecipientScreen';
import { PixReviewScreen, type ReviewNotice } from '../screens/pix/PixReviewScreen';
import { PixSentScreen } from '../screens/pix/PixSentScreen';
import { StatementScreen, type StatementState } from '../screens/StatementScreen';
import { useCadenceCapture } from '../signals/SignalsContext';
import { digitsToMoney, haptic, normalizeDigits } from '../ui';
import type { RootStackParamList } from './types';
import { useHoldWhileDeciding } from './useHoldWhileDeciding';
import { usePixOutcome } from './usePixOutcome';

type Props<K extends keyof RootStackParamList> = NativeStackScreenProps<RootStackParamList, K>;
type Nav = Props<keyof RootStackParamList>['navigation'];

const home = (navigation: Nav) => navigation.reset({ index: 0, routes: [{ name: 'Home' }] });

/** A new Pix: forget any draft, and count taps from the flow's first screen (home.md). */
export function useStartPix(navigation: Nav) {
  const { pix, signals } = useServices();
  return useCallback(() => {
    pix.start();
    signals.touch.reset();
    navigation.navigate('PixKey');
  }, [navigation, pix, signals]);
}

export function PixKeyRoute({ navigation }: Props<'PixKey'>) {
  const { pix } = useServices();
  const [lookup, setLookup] = useState<KeyLookupState>({ kind: 'idle' });
  return (
    <PixKeyScreen
      lookup={lookup}
      onClose={() => navigation.goBack()}
      onPaste={async () => {
        // Read only on this tap (iOS shows its own paste banner); never in the background.
        try {
          return await Clipboard.getStringAsync();
        } catch {
          return null;
        }
      }}
      onLookup={async (key) => {
        // The bank has no CNPJ keys: answered as not found without a call.
        if (/^\d{14}$/.test(key)) {
          setLookup({ kind: 'not_found' });
          return;
        }
        setLookup({ kind: 'looking' });
        const result = await pix.lookup(key);
        if (result.kind === 'found') {
          const firstTime = !pix.recents.some((r) => r.key === key);
          pix.choose(key, result.recipient);
          setLookup({ kind: 'idle' });
          navigation.navigate('PixRecipient', { firstTime });
        } else if (result.kind === 'not_found') {
          setLookup({ kind: 'not_found' });
        } else {
          setLookup({ kind: 'error', error: describeError(result.error, 'read') });
        }
      }}
    />
  );
}

export function PixRecipientRoute({ navigation, route }: Props<'PixRecipient'>) {
  const { pix } = useServices();
  const draft = pix.draft;
  useEffect(() => {
    if (!draft) home(navigation);
  }, [draft, navigation]);
  if (!draft) return null;
  return (
    <PixRecipientScreen
      recipient={draft.recipient}
      firstTime={route.params.firstTime}
      onConfirm={() => navigation.navigate('PixAmount')}
      onNotThem={() => navigation.goBack()}
    />
  );
}

export function PixAmountRoute({ navigation }: Props<'PixAmount'>) {
  const { pix, client } = useServices();
  const { t } = useI18n();
  const draft = pix.draft;
  const capture = useCadenceCapture('pix_amount');
  const [digits, setDigits] = useState(() =>
    draft?.amount ? normalizeDigits(draft.amount.replace('.', '')) : '',
  );
  const [balance, setBalance] = useState<Money | null>(null);
  const [limits, setLimits] = useState<PixLimits | null>(null);
  const [sent24h, setSent24h] = useState(0);
  useEffect(() => {
    if (!draft) {
      home(navigation);
      return;
    }
    let alive = true;
    // Reads for the inline notices; a failed read only leaves that notice out (the bank
    // checks the balance and the limits again).
    client
      .statement()
      .then((s) => {
        if (!alive) return;
        setBalance(s.balance_brl);
        setSent24h(pixOutLast24hCents(s, pix.now()));
      })
      .catch(() => undefined);
    client
      .pixLimits()
      .then((l) => alive && setLimits(l))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [client, draft, navigation, pix]);
  if (!draft) return null;
  return (
    <PixAmountScreen
      recipientName={draft.recipient.name}
      digits={digits}
      onDigits={setDigits}
      capture={capture}
      balance={balance}
      limits={limits}
      period={periodAt(pix.now())}
      sentLast24hCents={sent24h}
      onBack={() => navigation.goBack()}
      onAdjustLimit={() => navigation.navigate('SecLimits')}
      onSchedule={() => navigation.navigate('ComingSoon')}
      onContinue={() => {
        // The entry is finished: its cadence rides on this Pix's decision.
        capture.complete();
        pix.setAmount(digitsToMoney(digits));
        if (!pix.replacesUnanswered) {
          navigation.navigate('PixReview');
          return;
        }
        // 5.7 Q11: an earlier send has no answer and may have gone through; this different
        // Pix would replace it. Ask first; "Conferir" opens the statement.
        Alert.alert(t('pix.pending.replace.title'), t('pix.pending.replace.body'), [
          {
            text: t('pix.pending.replace.cancel'),
            style: 'cancel',
            onPress: () => navigation.navigate('Statement'),
          },
          {
            text: t('pix.pending.replace.confirm'),
            onPress: () => navigation.navigate('PixReview'),
          },
        ]);
      }}
    />
  );
}

export function PixReviewRoute({ navigation }: Props<'PixReview'>) {
  const { pix } = useServices();
  const go = usePixOutcome();
  const draft = pix.draft;
  // pix.md PIX-12: the send and its Idempotency-Key are made when the review opens.
  useState(() => pix.openReview());
  const [busy, setBusy] = useState(false);
  // A second tap delivered before the re-render still sees busy = false: a ref does not.
  const sending = useRef(false);
  // "X" stays enabled while deciding (PM, QA 5.7b m1): an answer that comes after the review
  // closed navigates nowhere; the send is kept and the same draft resumes (or joins) it.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  // A send that got no answer is resent with the same key, even after leaving this screen.
  const [notice, setNotice] = useState<ReviewNotice>(() =>
    pix.awaitingAnswer ? { kind: 'unconfirmed' } : { kind: 'none' },
  );
  useEffect(() => {
    if (!draft?.amount) home(navigation);
  }, [draft, navigation]);
  const locked = notice.kind === 'unconfirmed';
  // 5.7 Q8: no swipe and no Android back while the send is in flight or has no answer.
  useHoldWhileDeciding(navigation, busy || locked);
  if (!draft?.amount) return null;
  return (
    <PixReviewScreen
      recipient={draft.recipient}
      amount={draft.amount}
      busy={busy}
      notice={notice}
      // The draft is locked while its send has no answer (it may have booked).
      editLocked={locked}
      onClose={() => home(navigation)}
      onEdit={() => navigation.goBack()}
      onAdjustLimit={() => navigation.navigate('SecLimits')}
      onConfirm={async () => {
        if (sending.current) return;
        sending.current = true;
        haptic('confirm');
        setBusy(true);
        setNotice({ kind: 'none' });
        try {
          const outcome = await pix.confirm();
          if (!mounted.current) return;
          setNotice(go(outcome) ?? { kind: 'none' });
        } finally {
          sending.current = false;
          setBusy(false);
        }
      }}
    />
  );
}

/** Synthetic capture references for the face factors (demo mode), loaded once if missing. */
function useDemoCaptures(challenge: Challenge) {
  const { demo, client } = useServices();
  const [captures, setCaptures] = useState<string[] | null>(
    demo ? Object.keys(demo.face_captures) : null,
  );
  const kind = factorKind(challenge.factor);
  useEffect(() => {
    if ((kind === 'face' || kind === 'selfie') && captures === null) {
      client
        .demo()
        .then((d) => setCaptures(d ? Object.keys(d.face_captures) : null))
        .catch(() => setCaptures(null));
    }
  }, [kind, captures, client]);
  return captures;
}

/** PIX-22: the shared challenge shell, the Pix context strip, the relay with the session. */
export function PixChallengeRoute({ navigation, route }: Props<'PixChallenge'>) {
  const { pix } = useServices();
  const { locale } = useI18n();
  const go = usePixOutcome();
  const [challenge, setChallenge] = useState<Challenge>(route.params.challenge);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [wrong, setWrong] = useState(false);
  const [error, setError] = useState<ErrorCopy | null>(null);
  const [retryable, setRetryable] = useState(false);
  const [nonce, setNonce] = useState(0);
  const captures = useDemoCaptures(challenge);
  const kind = factorKind(challenge.factor);
  const dispatched = useRef(false);

  const apply = useCallback(
    (outcome: PixOutcome, afterAttempt: boolean) => {
      if (outcome.kind === 'challenge') {
        const switched = outcome.challenge.factor !== challenge.factor;
        setChallenge(outcome.challenge);
        setWrong(afterAttempt && !switched);
        setError(null);
        setRetryable(false);
        return;
      }
      const notice = go(outcome);
      if (notice?.kind === 'error') setError(notice.error);
      else if (notice) setError({ title: 'common.progress.slow' });
      setRetryable(outcome.kind === 'unavailable' || outcome.kind === 'unconfirmed');
    },
    [challenge, go],
  );

  const run = useCallback(
    async (call: () => Promise<PixOutcome>, afterAttempt: boolean, sendingCode: boolean) => {
      if (sendingCode) setSending(true);
      else setBusy(true);
      setError(null);
      const outcome = await call();
      setSending(false);
      setBusy(false);
      if (sendingCode) setNonce((n) => n + 1);
      apply(outcome, afterAttempt);
    },
    [apply],
  );

  useEffect(() => {
    if (kind === 'otp' && !challenge.dispatched && !dispatched.current) {
      dispatched.current = true;
      void run(() => pix.dispatch(challenge), false, true);
    }
  }, [kind, challenge, pix, run]);

  return (
    <ChallengeScreen
      challenge={challenge}
      origin="pix"
      context={`${formatBRL(route.params.context.amount, locale)} · ${route.params.context.name}`}
      demoCaptures={captures}
      busy={busy}
      sending={sending}
      wrong={wrong}
      error={error}
      dispatchNonce={nonce}
      onRetry={retryable ? () => void run(() => pix.retryLast(), true, false) : undefined}
      onResend={() => void run(() => pix.dispatch(challenge), false, true)}
      // Nothing was sent: back to the review; the next "Enviar Pix" is a new decision.
      onCancel={() => navigation.popTo('PixReview')}
      onSubmit={(answer) => void run(() => pix.attempt(challenge, answer), true, false)}
    />
  );
}

export function PixSentRoute({ navigation, route }: Props<'PixSent'>) {
  const { pix, signals } = useServices();
  return (
    <PixSentScreen
      operation={route.params.operation}
      released={route.params.released}
      onReceipt={() => navigation.navigate('PixReceipt', { operation: route.params.operation })}
      onAnother={() => {
        pix.start();
        signals.touch.reset();
        navigation.reset({ index: 1, routes: [{ name: 'Home' }, { name: 'PixKey' }] });
      }}
      onHome={() => home(navigation)}
    />
  );
}

export function PixReceiptRoute({ navigation, route }: Props<'PixReceipt'>) {
  const { t, locale } = useI18n();
  const { operation } = route.params;
  return (
    <PixReceiptScreen
      operation={operation}
      onClose={() => navigation.goBack()}
      onCopyId={() => void Clipboard.setStringAsync(operation.operation_id).catch(() => undefined)}
      onShare={() =>
        void Share.share({ message: receiptText(operation, t, locale) }).catch(() => undefined)
      }
    />
  );
}

export function PixDeniedRoute({ navigation, route }: Props<'PixDenied'>) {
  const { pix } = useServices();
  return (
    <PixDeniedScreen
      variant={route.params.variant}
      period={route.params.period}
      onHome={() => home(navigation)}
      onTalk={() => navigation.navigate('ComingSoon')}
      onNotMe={() => navigation.navigate('ComingSoon')}
      onAdjustLimit={() => navigation.navigate('SecLimits')}
      onRetry={() =>
        // A new decision for the same draft (a new key: the last send was answered).
        navigation.reset({
          index: 1,
          routes: [{ name: 'Home' }, { name: pix.draft?.amount ? 'PixReview' : 'PixKey' }],
        })
      }
    />
  );
}

/** Each minute (the relative line); the deadline itself is a clock time. */
const TICK_MS = 30_000;

export function PixHeldRoute({ navigation, route }: Props<'PixHeld'>) {
  const { pix } = useServices();
  const go = usePixOutcome();
  const [operation, setOperation] = useState(route.params.operation);
  const [now, setNow] = useState(() => pix.now());
  const [offline, setOffline] = useState(false);
  const [gone, setGone] = useState(false);

  useFocusEffect(
    useCallback(() => {
      const tick = setInterval(() => setNow(pix.now()), TICK_MS);
      const poller = new HeldPoller({
        read: () => pix.refresh(route.params.operation.operation_id),
        onRead: (op) => {
          setOffline(false);
          setOperation(op);
          setNow(pix.now());
          const outcome = finalOutcome(op);
          if (outcome) {
            haptic(outcome.kind === 'sent' ? 'success' : 'error');
            go(outcome);
          }
        },
        onError: (error) =>
          setOffline(describeError(error, 'read').title === 'common.offline.banner'),
      });
      void poller.run().then((end) => {
        // 404: the bank no longer finds it; its state is unknown (QA 5.7 m5). A 401 ends the
        // session, which the session manager handles.
        if (end === 'gone') setGone(true);
      });
      const appState = AppState.addEventListener('change', (state) => {
        if (state === 'active') poller.poke();
      });
      return () => {
        poller.stop();
        clearInterval(tick);
        appState.remove();
      };
    }, [go, pix, route.params.operation.operation_id]),
  );

  return (
    <PixHeldScreen
      operation={operation}
      why={route.params.why}
      now={now}
      offline={offline}
      gone={gone}
      onHome={() => home(navigation)}
      onCancel={() => navigation.navigate('ComingSoon')}
    />
  );
}

/** Opens what a statement row is about: a held Pix, or a sent Pix's receipt. */
export function openRow(navigation: Nav, row: ActivityRow) {
  if (row.kind !== 'pix') return;
  if (row.status === 'review') {
    navigation.navigate('PixHeld', { operation: row.operation, why: null });
  } else if (row.status === 'done') {
    navigation.navigate('PixReceipt', { operation: row.operation });
  }
}

export function StatementRoute({ navigation }: Props<'Statement'>) {
  const { client, store, signals } = useServices();
  const [state, setState] = useState<StatementState>({ kind: 'loading' });
  const [filter, setFilter] = useState<ActivityFilter>('all');
  const [hidden, setHidden] = useState(false);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let alive = true;
    client
      .statement()
      .then((s): StatementState => ({ kind: 'ready', rows: activityRows(s) }))
      .catch((): StatementState => ({ kind: 'error' }))
      .then((next) => alive && setState(next));
    return () => {
      alive = false;
    };
  }, [client, round]);
  useEffect(() => {
    void store.get(STORE_KEYS.balanceHidden).then((v) => setHidden(v === '1'));
  }, [store]);
  return (
    <StatementScreen
      state={state}
      filter={filter}
      hidden={hidden}
      now={signals.clock()}
      onFilter={setFilter}
      onOpen={(row) => openRow(navigation, row)}
      onRetry={() => {
        setState({ kind: 'loading' });
        setRound((n) => n + 1);
      }}
      onBack={() => navigation.goBack()}
    />
  );
}
