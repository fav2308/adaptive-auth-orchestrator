/**
 * Typing cadence (`typing.*`, ADR-0052 §2) from timestamps only. The recorder is told the
 * length of the text before and after each change and when it happened; it never sees the
 * text, which key was pressed or how long it was held.
 *
 * - `sample_size` is the number of intervals between length changes (2..256); fewer than 2
 *   is no signal (null). Past 256 only the latest 256 intervals are kept.
 * - Each interval is capped at 5000 ms before the statistics, so the mean and the stdev always
 *   fit the contract's 0..5000 range (a long pause reads as 5 s).
 * - `pasted`: a change that added more than one character at once.
 */
import type { TypingSignals } from './appSignals';
import { boundedInterval, intervalStats } from './stats';

export type TypedField = TypingSignals['field'];

export const TYPING_MIN_SAMPLE = 2;
export const TYPING_MAX_SAMPLE = 256;
export const TYPING_MAX_INTERVAL_MS = 5000;

export class CadenceRecorder {
  private lastAt: number | null = null;
  private intervals: number[] = [];
  private pastedSeen = false;

  /** A change of the field's text length, at time `at` (ms). Same length: not a change. */
  change(previousLength: number, nextLength: number, at: number): void {
    if (previousLength === nextLength) return;
    if (nextLength - previousLength > 1) this.pastedSeen = true;
    if (this.lastAt !== null) {
      this.intervals.push(boundedInterval(this.lastAt, at, TYPING_MAX_INTERVAL_MS));
      if (this.intervals.length > TYPING_MAX_SAMPLE) this.intervals.shift();
    }
    this.lastAt = at;
  }

  reset(): void {
    this.lastAt = null;
    this.intervals = [];
    this.pastedSeen = false;
  }

  get pasted(): boolean {
    return this.pastedSeen;
  }

  /** The statistics so far, or null below the minimum sample. */
  snapshot(field: TypedField): TypingSignals | null {
    if (this.intervals.length < TYPING_MIN_SAMPLE) return null;
    const stats = intervalStats(this.intervals)!;
    return {
      field,
      sample_size: stats.count,
      interval_mean_ms: stats.mean,
      interval_stdev_ms: stats.stdev,
      pasted: this.pastedSeen,
    };
  }
}

/** How long a finished entry may ride on the next decision (the server refuses older). */
export const TYPING_MAX_AGE_MS = 5 * 60 * 1000;

/**
 * The last finished entry per field, in memory only. The password typed on LOG-11 rides on the
 * login and, if the bank asks for it, on the binding that follows.
 */
export class TypingRegistry {
  private readonly entries = new Map<TypedField, { signals: TypingSignals; at: number }>();

  commit(signals: TypingSignals | null, at: number): void {
    if (signals) this.entries.set(signals.field, { signals, at });
  }

  latest(field: TypedField, now: number): TypingSignals | null {
    const entry = this.entries.get(field);
    if (!entry || now - entry.at > TYPING_MAX_AGE_MS || now < entry.at) return null;
    return entry.signals;
  }

  clear(): void {
    this.entries.clear();
  }
}
