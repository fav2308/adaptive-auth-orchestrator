/**
 * The last `app_signals` the app built, kept in memory only for SEC-40 ("what we sent on your
 * last access"). Never written to disk: it is gone when the app closes.
 */
import type { AppSignalsV1 } from './appSignals';

type Listener = (value: AppSignalsV1 | null) => void;

export class LastSent {
  private value: AppSignalsV1 | null = null;
  private listeners = new Set<Listener>();

  get current(): AppSignalsV1 | null {
    return this.value;
  }

  set(value: AppSignalsV1 | null): void {
    this.value = value;
    for (const listener of this.listeners) listener(value);
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
}
