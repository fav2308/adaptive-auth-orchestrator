import { createContext, useContext, useState, type ReactNode } from 'react';

import type { BankClient } from '../api/client';
import type { DemoStatus } from '../api/types';
import type { DeviceCredential, RememberedAccount } from '../device/credential';
import type { SecureStorePort } from '../device/ports';
import type { AuthFlow } from './authFlow';
import { PendingStore } from './pending';

export interface AppServices {
  client: BankClient;
  flow: AuthFlow;
  store: SecureStorePort;
  credential: DeviceCredential;
  /** Demo mode status from the bank (null outside demo mode or offline at start). */
  demo: DemoStatus | null;
  account: RememberedAccount | null;
}

interface Ctx extends AppServices {
  pending: PendingStore;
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
  return (
    <ServicesContext.Provider value={{ ...value, pending }}>{children}</ServicesContext.Provider>
  );
}

export function useServices(): Ctx {
  const ctx = useContext(ServicesContext);
  if (!ctx) throw new Error('useServices outside AppServicesProvider');
  return ctx;
}
