/** Mean and standard deviation of intervals, rounded to whole milliseconds. */
export interface IntervalStats {
  count: number;
  mean: number;
  stdev: number;
}

/**
 * Population standard deviation (divides by n): the phone describes the intervals it saw; the
 * orchestrator's baseline does its own statistics over many events.
 */
export function intervalStats(intervals: readonly number[]): IntervalStats | null {
  if (intervals.length === 0) return null;
  const mean = intervals.reduce((a, b) => a + b, 0) / intervals.length;
  const variance = intervals.reduce((a, b) => a + (b - mean) ** 2, 0) / intervals.length;
  return {
    count: intervals.length,
    mean: Math.round(mean),
    stdev: Math.round(Math.sqrt(variance)),
  };
}

/** An interval between two timestamps, kept inside [0, max] (a clock step never goes negative). */
export function boundedInterval(from: number, to: number, max: number): number {
  return Math.min(max, Math.max(0, to - from));
}
