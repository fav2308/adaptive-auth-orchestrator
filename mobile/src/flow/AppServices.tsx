import { createContext, useContext, useState, type ReactNode } from 'react';

import type { BankClient } from '../api/client';
import type { DemoStatus } from '../api/types';
import type { ScenarioStore } from '../demo/scenarios';
import type { DeviceCredential, RememberedAccount } from '../device/credential';
import type { SecureStorePort } from '../device/ports';
import type { StartRoute } from '../navigation/types';
import { SignalsProvider, type SignalServices } from '../signals/SignalsContext';
import type { ActionKind, AuthFlow, FlowOutcome } from './authFlow';
import type { PixFlow } from './pixFlow';
import type { AppPrefs } from './prefs';
import { PendingStore, RetryMailbox } from './pending';

export interface AppServices {
  client: BankClient;
  flow: AuthFlow;
  /** Pix send, its challenge relay and the held-Pix reads (5.7). */
  pix: PixFlow;
  /** Appearance and language (Você). */
  prefs: AppPrefs;
  store: SecureStorePort;
  credential: DeviceCredential;
  /** Demo mode status from the bank (null outside demo mode or offline at start). */
  demo: DemoStatus | null;
  account: RememberedAccount | null;
  signals: SignalServices;
  scenarios: ScenarioStore;
  /** The demo panel is reachable: the bank reports demo mode and the build flag is on. */
  demoEnabled: boolean;
  baseUrl: string;
  dashboardUrl: string;
  uuid: () => string;
  /** Where the navigator starts after a restart (new_device, reset). */
  startAt?: StartRoute;
  /** Builds the services again from the secure store (a new install id, a reset). */
  restart?: (startAt?: StartRoute) => void;
}

export interface RetriedOutcome {
  kind: ActionKind;
  outcome: FlowOutcome;
}

interface Ctx extends AppServices {
  pending: PendingStore;
  retried: RetryMailbox<RetriedOutcome>;
}

const ServicesContext = createContext<Ctx | null>(null);

export function AppServicesProvider({
  value,
  children,
}: {
  value: AppServices;
  children: ReactNode;
}) {
  // Who is (or was last) signed in on this install: starts from the remembered account.
  const [pending] = useState(() => {
    const store = new PendingStore();
    if (value.account) store.start(value.account);
    return store;
  });
  const [retried] = useState(() => new RetryMailbox<RetriedOutcome>());
  return (
    <ServicesContext.Provider value={{ ...value, pending, retried }}>
      <SignalsProvider value={value.signals}>{children}</SignalsProvider>
    </ServicesContext.Provider>
  );
}

export function useServices(): Ctx {
  const ctx = useContext(ServicesContext);
  if (!ctx) throw new Error('useServices outside AppServicesProvider');
  return ctx;
}
