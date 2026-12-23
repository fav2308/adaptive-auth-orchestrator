/**
 * Polls a held Pix (PIX-25) until its review ends: `GET /v1/pix/{id}` with a backoff (5 s,
 * doubling up to 30 s, the design's pace once settled). Each read lets the bank ask the
 * orchestrator; the first read past the deadline answers `expired` (ADR-0034).
 *
 * Stops on: a final state (completed or denied), `stop()` (the screen closed), the session
 * ending (401: the navigator takes the person to login) and an operation that is not there
 * (404). A network error is not a stop: the review goes on, the next read comes later.
 */
import { BankApiError } from '../api/errors';
import type { Operation } from '../api/types';

export const POLL_FIRST_MS = 5000;
export const POLL_MAX_MS = 30000;

export type PollEnd = 'final' | 'stopped' | 'session_ended' | 'gone';

export interface HeldPollerOptions {
  read: () => Promise<Operation>;
  /** Every successful read, final or not. */
  onRead: (operation: Operation) => void;
  /** A read failed (offline, the bank down): the screen shows the last known state. */
  onError?: (error: unknown) => void;
  firstMs?: number;
  maxMs?: number;
}

export function isFinal(operation: Operation): boolean {
  return operation.status === 'completed' || operation.status === 'denied';
}

export function nextDelay(previous: number, max: number): number {
  return Math.min(previous * 2, max);
}

export class HeldPoller {
  private stopped = false;
  private wake: (() => void) | null = null;

  constructor(private readonly options: HeldPollerOptions) {}

  stop(): void {
    this.stopped = true;
    this.wake?.();
  }

  /** Read now (the app came back to the foreground) instead of waiting out the delay. */
  poke(): void {
    this.wake?.();
  }

  private wait(ms: number): Promise<void> {
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        this.wake = null;
        resolve();
      };
      const timer = setTimeout(done, ms);
      this.wake = done;
    });
  }

  async run(): Promise<PollEnd> {
    const max = this.options.maxMs ?? POLL_MAX_MS;
    let delay = this.options.firstMs ?? POLL_FIRST_MS;
    for (;;) {
      await this.wait(delay);
      if (this.stopped) return 'stopped';
      try {
        const operation = await this.options.read();
        if (this.stopped) return 'stopped';
        this.options.onRead(operation);
        if (isFinal(operation)) return 'final';
      } catch (error) {
        if (this.stopped) return 'stopped';
        if (error instanceof BankApiError && error.status === 401) return 'session_ended';
        if (error instanceof BankApiError && error.status === 404) return 'gone';
        this.options.onError?.(error);
      }
      delay = nextDelay(delay, max);
    }
  }
}
