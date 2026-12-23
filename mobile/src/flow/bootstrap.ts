import { BankClient } from '../api/client';
import { SessionManager } from '../api/session';
import {
  loadAccount,
  loadOrCreateCredential,
  saveAccount,
  type RememberedAccount,
} from '../device/credential';
import type { CryptoPort, SecureStorePort } from '../device/ports';
import { noSignals, type AppSignalsBuilder } from '../signals/appSignals';
import type { AppServices } from './AppServices';
import { AuthFlow } from './authFlow';

export interface BootstrapDeps {
  baseUrl: string;
  store: SecureStorePort;
  crypto: CryptoPort;
  fetchImpl?: typeof fetch;
  signals?: AppSignalsBuilder;
  clock?: () => number;
}

/** First launch creates the device credential; every launch loads it and asks for demo mode. */
export async function bootstrap(deps: BootstrapDeps): Promise<AppServices> {
  const credential = await loadOrCreateCredential(deps.store, deps.crypto);
  const account: RememberedAccount | null = await loadAccount(deps.store);
  const client = new BankClient({
    baseUrl: deps.baseUrl,
    session: new SessionManager(deps.clock),
    fetchImpl: deps.fetchImpl,
    maxAttempts: 2,
  });
  const flow = new AuthFlow({
    client,
    credential,
    uuid: () => deps.crypto.randomUUID(),
    signals: deps.signals ?? noSignals,
    onSession: (session) =>
      saveAccount(deps.store, { handle: session.handle, firstName: session.firstName }),
  });
  let demo = null;
  try {
    demo = await client.demo();
  } catch {
    demo = null; // offline or the bank is down: the picker shows its own state
  }
  return { client, flow, store: deps.store, credential, demo, account };
}
