/**
 * The `pix_burst` scenario (ADR-0052 §3, demo-panel.md): N **real** Pix sent fast to a
 * SYNTHETIC key, one Idempotency-Key each, each with the scenario's `app_signals`. Velocity is
 * the orchestrator's own `PixVolumeStore`, so the app overrides nothing; the effect on
 * `PIX_VELOCITY_1H` is in the shadow scorer only. A step-up is not answered here: it is logged
 * and left to expire.
 */
import type { BankClient } from '../api/client';
import { createAction } from '../api/idempotency';
import type { ActionStatus, PixBody } from '../api/types';
import type { AppSignalsBuilder } from '../signals/appSignals';

/** A SYNTHETIC random Pix key (never a real person's). */
export const BURST_KEY = '6d0c5c3e-0b1a-4c5e-9f00-0000000b0057';
export const BURST_COUNT = 5;
export const BURST_AMOUNT = '700.00';
export const BURST_INTERVAL_S = 20;

export type BurstOutcome = ActionStatus | 'error';

export interface BurstResult {
  at: number;
  amount: string;
  outcome: BurstOutcome;
}

/** Sends one Pix. The real one uses the bank client; tests use a fake. */
export interface PixSender {
  send(amount: string): Promise<BurstOutcome>;
}

export function bankPixSender(
  client: BankClient,
  signals: AppSignalsBuilder,
  uuid: () => string,
): PixSender {
  return {
    async send(amount) {
      // Always tagged pix_burst, even if the scenario changes while the burst runs.
      const built = await signals.build('pix', { id: 'pix_burst' });
      const body: PixBody = {
        key: BURST_KEY,
        amount_brl: amount,
        ...(built ? { app_signals: built } : {}),
      };
      try {
        const result = await client.pix(createAction(body, uuid));
        return result.status;
      } catch {
        return 'error';
      }
    },
  };
}

export interface BurstOptions {
  sender: PixSender;
  clock: () => number;
  count?: number;
  amount?: string;
  intervalMs?: number;
  sleep?: (ms: number) => Promise<void>;
  onResult?: (result: BurstResult, sent: number, total: number) => void;
}

export class PixBurst {
  private stopped = false;
  private wake: (() => void) | null = null;

  constructor(private readonly options: BurstOptions) {}

  /** Stops after the Pix in flight, and ends the wait at once (no timer left behind). */
  stop(): void {
    this.stopped = true;
    this.wake?.();
  }

  private wait(ms: number): Promise<void> {
    return new Promise((resolve) => {
      const timer = setTimeout(resolve, ms);
      this.wake = () => {
        clearTimeout(timer);
        resolve();
      };
    });
  }

  get total(): number {
    return this.options.count ?? BURST_COUNT;
  }

  /** Sends until done or stopped; resolves with the results. */
  async run(): Promise<BurstResult[]> {
    const { sender, clock, onResult } = this.options;
    const amount = this.options.amount ?? BURST_AMOUNT;
    const interval = this.options.intervalMs ?? BURST_INTERVAL_S * 1000;
    const sleep = this.options.sleep ?? ((ms: number) => this.wait(ms));
    const results: BurstResult[] = [];
    for (let i = 0; i < this.total && !this.stopped; i++) {
      if (i > 0) await sleep(interval);
      if (this.stopped) break;
      const outcome = await sender.send(amount);
      const result = { at: clock(), amount, outcome };
      results.push(result);
      onResult?.(result, results.length, this.total);
    }
    return results;
  }
}
