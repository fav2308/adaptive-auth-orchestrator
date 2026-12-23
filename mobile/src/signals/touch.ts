/**
 * Touch cadence (`touch.*`, ADR-0052 §2): a count of taps and the intervals between them.
 * The recorder receives a timestamp per tap, never a coordinate or a target.
 *
 * Window: the taps since the last decision was built (a flow's screens), dropped after
 * 5 minutes without a tap. Fewer than 2 taps is no signal (null).
 */
import type { TouchSignals } from './appSignals';
import { boundedInterval, intervalStats } from './stats';

export const TOUCH_MAX_COUNT = 1000;
export const TOUCH_MAX_INTERVAL_MS = 10000;
export const TOUCH_IDLE_RESET_MS = 5 * 60 * 1000;

export class TouchRecorder {
  private count = 0;
  private lastAt: number | null = null;
  private intervals: number[] = [];

  tap(at: number): void {
    if (this.lastAt !== null && at - this.lastAt > TOUCH_IDLE_RESET_MS) this.reset();
    if (this.count >= TOUCH_MAX_COUNT) return;
    this.count += 1;
    if (this.lastAt !== null) {
      this.intervals.push(boundedInterval(this.lastAt, at, TOUCH_MAX_INTERVAL_MS));
    }
    this.lastAt = at;
  }

  reset(): void {
    this.count = 0;
    this.lastAt = null;
    this.intervals = [];
  }

  snapshot(now: number): TouchSignals | null {
    if (this.lastAt !== null && now - this.lastAt > TOUCH_IDLE_RESET_MS) return null;
    const stats = intervalStats(this.intervals);
    if (!stats) return null;
    return {
      tap_count: this.count,
      interval_mean_ms: stats.mean,
      interval_stdev_ms: stats.stdev,
    };
  }
}
