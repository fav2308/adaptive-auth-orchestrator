/**
 * Route components: they connect the prop-driven screens to the services and navigation.
 */
import { useFocusEffect } from '@react-navigation/native';
import type { NativeStackScreenProps } from '@react-navigation/native-stack';
import { useCallback, useEffect, useRef, useState } from 'react';

import type { BankClient } from '../api/client';
import { appVersion } from '../config';
import { describeError, type ErrorCopy } from '../api/errors';
import type { Challenge } from '../api/types';
import { forgetAccount, STORE_KEYS } from '../device/credential';
import { useServices, type RetriedOutcome } from '../flow/AppServices';
import type { FlowOutcome } from '../flow/authFlow';
import { BindingScreen } from '../screens/BindingScreen';
import { BoundScreen } from '../screens/BoundScreen';
import { ChallengeScreen, factorKind } from '../screens/ChallengeScreen';
import { ComingSoonScreen } from '../screens/ComingSoonScreen';
import { CustomerPickerScreen, type PickerState } from '../screens/CustomerPickerScreen';
import { DeniedScreen } from '../screens/DeniedScreen';
import { HomeScreen, type BalanceState } from '../screens/HomeScreen';
import { PasswordScreen } from '../screens/PasswordScreen';
import { ReplaceDeviceScreen } from '../screens/ReplaceDeviceScreen';
import { ReviewScreen } from '../screens/ReviewScreen';
import { UnavailableScreen } from '../screens/UnavailableScreen';
import { WelcomeScreen } from '../screens/WelcomeScreen';
import { afterLoginRoute } from './afterLogin';
import type { RootStackParamList } from './types';
import { useOutcome } from './useOutcome';

type Props<K extends keyof RootStackParamList> = NativeStackScreenProps<RootStackParamList, K>;

/** Back to the start of login: unlock for a remembered account, else the welcome screen. */
function useBackToStart(navigation: Props<keyof RootStackParamList>['navigation']) {
  const { pending } = useServices();
  return useCallback(() => {
    const known = pending.current;
    if (known) pending.start(known);
    navigation.reset({
      index: 0,
      routes: known ? [{ name: 'Password', params: { mode: 'unlock' } }] : [{ name: 'Welcome' }],
    });
  }, [navigation, pending]);
}

/**
 * When this screen is focused again after a retry from the 503 screen, apply the retry's
 * answer here, as if this screen's own call had answered.
 */
function useRetried(apply: (retried: RetriedOutcome) => void) {
  const { retried } = useServices();
  useFocusEffect(
    useCallback(() => {
      const delivered = retried.take();
      if (delivered) apply(delivered);
    }, [retried, apply]),
  );
}

/** Opens DEMO-01, only when the bank reports demo mode (else no hidden gesture at all). */
function useOpenDemo(navigation: Props<keyof RootStackParamList>['navigation']) {
  const { demoEnabled } = useServices();
  return demoEnabled ? () => navigation.navigate('DemoPanel') : undefined;
}

export function WelcomeRoute({ navigation }: Props<'Welcome'>) {
  return (
    <WelcomeScreen
      onOpenAccount={() => navigation.navigate('ComingSoon')}
      onHaveAccount={() => navigation.navigate('CustomerPicker')}
      onOpenDemo={useOpenDemo(navigation)}
    />
  );
}

export function ComingSoonRoute({ navigation }: Props<'ComingSoon'>) {
  return <ComingSoonScreen onClose={() => navigation.goBack()} />;
}

async function loadPicker(client: BankClient): Promise<PickerState> {
  try {
    const customers = await client.customers();
    return { kind: 'ready', customers: customers ?? [] };
  } catch (error) {
    const copy = describeError(error, 'read');
    return { kind: 'error', error: copy, offline: copy.title === 'common.offline.banner' };
  }
}

export function CustomerPickerRoute({ navigation }: Props<'CustomerPicker'>) {
  const { client, pending } = useServices();
  const [state, setState] = useState<PickerState>({ kind: 'loading' });
  const [round, setRound] = useState(0);
  useEffect(() => {
    let alive = true;
    void loadPicker(client).then((next) => alive && setState(next));
    return () => {
      alive = false;
    };
  }, [client, round]);
  return (
    <CustomerPickerScreen
      state={state}
      onRetry={() => {
        setState({ kind: 'loading' });
        setRound((n) => n + 1);
      }}
      onOpenAccount={() => navigation.navigate('ComingSoon')}
      onPick={(c) => {
        pending.start({ handle: c.handle, firstName: c.first_name });
        navigation.navigate('Password', { mode: 'new' });
      }}
    />
  );
}

export function PasswordRoute({ navigation, route }: Props<'Password'>) {
  const { flow, pending, store } = useServices();
  const go = useOutcome('login');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorCopy | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [who] = useState(() => pending.current);
  const openDemo = useOpenDemo(navigation);
  useEffect(() => {
    // Nobody to log in (no remembered account, no picked customer): start from the welcome.
    if (!who) navigation.reset({ index: 0, routes: [{ name: 'Welcome' }] });
  }, [who, navigation]);

  const applyOutcome = useCallback(
    (outcome: FlowOutcome) => {
      setError(go(outcome));
      if (outcome.kind !== 'needs_binding' && outcome.kind !== 'replace_device') {
        setResetKey((k) => k + 1);
      }
    },
    [go],
  );
  useRetried(useCallback(({ outcome }) => applyOutcome(outcome), [applyOutcome]));

  const handle = async (run: () => Promise<FlowOutcome>) => {
    setBusy(true);
    setError(null);
    const outcome = await run();
    setBusy(false);
    applyOutcome(outcome);
  };

  if (!who) return null;
  return (
    <PasswordScreen
      mode={route.params.mode}
      firstName={who.firstName}
      busy={busy}
      error={error}
      notice={route.params.notice ?? null}
      resetKey={resetKey}
      onOpenDemo={openDemo}
      onSubmit={(password) => {
        pending.setPassword(password);
        void handle(() => flow.login(who.handle, password));
      }}
      onRetry={() => void handle(() => flow.retryLast())}
      onSwitchAccount={async () => {
        await forgetAccount(store);
        pending.clear();
        navigation.reset({ index: 0, routes: [{ name: 'Welcome' }] });
      }}
    />
  );
}

export function BindingRoute() {
  const { flow, pending } = useServices();
  const go = useOutcome('login');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorCopy | null>(null);
  useRetried(useCallback(({ outcome }) => setError(go(outcome)), [go]));
  return (
    <BindingScreen
      busy={busy}
      error={error}
      onContinue={async () => {
        const p = pending.current;
        if (!p?.password) {
          setError(describeError(null, 'login'));
          return;
        }
        setBusy(true);
        setError(null);
        const outcome = await flow.bind(p.handle, p.password);
        setBusy(false);
        setError(go(outcome));
      }}
    />
  );
}

export function ReplaceDeviceRoute({ route }: Props<'ReplaceDevice'>) {
  const { flow, pending } = useServices();
  const go = useOutcome('login');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorCopy | null>(null);
  useRetried(useCallback(({ outcome }) => setError(go(outcome)), [go]));
  return (
    <ReplaceDeviceScreen
      devices={route.params.devices}
      busy={busy}
      error={error}
      onReplace={async (bindingId) => {
        const p = pending.current;
        if (!p?.password) {
          setError(describeError(null, 'login'));
          return;
        }
        setBusy(true);
        setError(null);
        const outcome = await flow.bind(p.handle, p.password, bindingId);
        setBusy(false);
        setError(go(outcome));
      }}
    />
  );
}

export function ChallengeRoute({ navigation, route }: Props<'Challenge'>) {
  const { flow, pending, demo: bootDemo, client } = useServices();
  const go = useOutcome('challenge');
  const backToStart = useBackToStart(navigation);
  const { origin } = route.params;
  const [challenge, setChallenge] = useState<Challenge>(route.params.challenge);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [wrong, setWrong] = useState(false);
  const [error, setError] = useState<ErrorCopy | null>(null);
  const [nonce, setNonce] = useState(0);
  const [captures, setCaptures] = useState<string[] | null>(
    bootDemo ? Object.keys(bootDemo.face_captures) : null,
  );
  const flowToken = pending.current?.flowToken ?? null;
  const kind = factorKind(challenge.factor);
  const dispatched = useRef(false);

  const apply = useCallback(
    (outcome: FlowOutcome, afterAttempt: boolean) => {
      if (outcome.kind === 'challenge') {
        // Still pending after an answer on the same factor: it was wrong. A switched factor
        // (CHL-05) starts clean.
        const switched = outcome.challenge.factor !== challenge.factor;
        setChallenge(outcome.challenge);
        setWrong(afterAttempt && !switched);
        return;
      }
      setError(go(outcome));
    },
    [challenge, go],
  );
  useRetried(useCallback(({ kind, outcome }) => apply(outcome, kind === 'attempt'), [apply]));

  const send = useCallback(async () => {
    setSending(true);
    setError(null);
    const outcome = await flow.dispatch(challenge, flowToken, origin);
    setSending(false);
    setNonce((n) => n + 1);
    apply(outcome, false);
  }, [apply, challenge, flow, flowToken, origin]);

  // The OTP is sent when the screen opens (CHL-02 "Sending").
  useEffect(() => {
    if (kind === 'otp' && !challenge.dispatched && !dispatched.current) {
      dispatched.current = true;
      void send();
    }
  }, [kind, challenge.dispatched, send]);

  // Demo captures, if the bank was not reachable at start.
  useEffect(() => {
    if ((kind === 'face' || kind === 'selfie') && captures === null) {
      client
        .demo()
        .then((d) => setCaptures(d ? Object.keys(d.face_captures) : null))
        .catch(() => setCaptures(null));
    }
  }, [kind, captures, client]);

  return (
    <ChallengeScreen
      challenge={challenge}
      origin={origin}
      demoCaptures={captures}
      busy={busy}
      sending={sending}
      wrong={wrong}
      error={error}
      dispatchNonce={nonce}
      onResend={() => void send()}
      onCancel={backToStart}
      onSubmit={async (answer) => {
        setBusy(true);
        setError(null);
        const outcome = await flow.attempt(challenge, flowToken, origin, answer);
        setBusy(false);
        apply(outcome, true);
      }}
    />
  );
}

export function UnavailableRoute({ navigation }: Props<'Unavailable'>) {
  const { flow, retried } = useServices();
  const [busy, setBusy] = useState(false);
  return (
    <UnavailableScreen
      busy={busy}
      onStatus={() => navigation.navigate('ComingSoon')}
      onRetry={async () => {
        const kind = flow.lastKind ?? 'login';
        setBusy(true);
        const outcome = await flow.retryLast();
        setBusy(false);
        if (outcome.kind === 'unavailable') return; // still down: stay, calm
        // Leave the stack (back never returns to a stale 503) and let the screen that made
        // the call show the answer: a wrong code, an error, or the next step.
        retried.put({ kind, outcome });
        navigation.goBack();
      }}
    />
  );
}

export function DeniedRoute({ navigation, route }: Props<'Denied'>) {
  const backToStart = useBackToStart(navigation);
  return (
    <DeniedScreen
      variant={route.params.variant}
      onBack={backToStart}
      onRestart={backToStart}
      onNotMe={() => navigation.navigate('ComingSoon')}
    />
  );
}

export function ReviewRoute({ navigation }: Props<'Review'>) {
  const backToStart = useBackToStart(navigation);
  return <ReviewScreen onBack={backToStart} />;
}

export function BoundRoute({ navigation }: Props<'Bound'>) {
  const { signals } = useServices();
  return (
    <BoundScreen
      onContinue={() =>
        navigation.reset({ index: 0, routes: [{ name: afterLoginRoute(signals.settings) }] })
      }
    />
  );
}

export function HomeRoute({ navigation }: Props<'Home'>) {
  const { client, flow, store, pending } = useServices();
  const openDemo = useOpenDemo(navigation);
  // Who is signed in comes from the flow, not from reading the session while rendering.
  const [firstName] = useState(() => pending.current?.firstName ?? '');
  const [balance, setBalance] = useState<BalanceState>({ kind: 'loading' });
  const [hidden, setHidden] = useState(false);

  const [round, setRound] = useState(0);

  useEffect(() => {
    let alive = true;
    // A 401 ends the session; the navigator's listener takes the person to login.
    client
      .me()
      .then((me): BalanceState => ({ kind: 'ready', balance: me.balance_brl }))
      .catch((): BalanceState => ({ kind: 'error' }))
      .then((next) => alive && setBalance(next));
    return () => {
      alive = false;
    };
  }, [client, round]);

  useEffect(() => {
    void store.get(STORE_KEYS.balanceHidden).then((v) => setHidden(v === '1'));
  }, [store]);

  return (
    <HomeScreen
      firstName={firstName}
      balance={balance}
      hidden={hidden}
      onRetry={() => {
        setBalance({ kind: 'loading' });
        setRound((n) => n + 1);
      }}
      onToggleHidden={() => {
        const next = !hidden;
        setHidden(next);
        void store.set(STORE_KEYS.balanceHidden, next ? '1' : '0');
      }}
      onSignOut={async () => {
        await flow.signOut();
        await forgetAccount(store);
        pending.clear();
        navigation.reset({ index: 0, routes: [{ name: 'Welcome' }] });
      }}
      onOpenSignals={() => navigation.navigate('Signals')}
      version={appVersion()}
      onOpenDemo={openDemo}
    />
  );
}
