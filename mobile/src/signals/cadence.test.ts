import { CadenceRecorder, TYPING_MAX_AGE_MS, TYPING_MAX_SAMPLE, TypingRegistry } from './cadence';
import { intervalStats } from './stats';
import { TouchRecorder, TOUCH_IDLE_RESET_MS, TOUCH_MAX_COUNT } from './touch';

/** Types one character per timestamp: lengths 0 -> 1 -> 2 ... */
function typed(times: number[]) {
  const r = new CadenceRecorder();
  times.forEach((at, i) => r.change(i, i + 1, at));
  return r;
}

describe('typing cadence (timestamps only)', () => {
  it('mean and stdev of the intervals between length changes', () => {
    // intervals 100, 200, 300: mean 200, population stdev sqrt(20000/3) = 81.6 -> 82
    expect(typed([0, 100, 300, 600]).snapshot('password')).toEqual({
      field: 'password',
      sample_size: 3,
      interval_mean_ms: 200,
      interval_stdev_ms: 82,
      pasted: false,
    });
  });

  it('a steady typist has stdev 0', () => {
    expect(typed([0, 150, 300, 450]).snapshot('pix_amount')).toMatchObject({
      field: 'pix_amount',
      interval_mean_ms: 150,
      interval_stdev_ms: 0,
    });
  });

  it('needs at least 2 intervals (min sample size 2)', () => {
    expect(typed([]).snapshot('password')).toBeNull();
    expect(typed([0]).snapshot('password')).toBeNull();
    expect(typed([0, 100]).snapshot('password')).toBeNull();
    expect(typed([0, 100, 200]).snapshot('password')?.sample_size).toBe(2);
  });

  it('keeps at most 256 intervals (the latest ones)', () => {
    // 40 quick intervals of 10 ms, then 259 of 100 ms: only the latest 256 count.
    const times = [0];
    for (let i = 0; i < 299; i++) times.push(times[i]! + (i < 40 ? 10 : 100));
    const snap = typed(times).snapshot('password')!;
    expect(snap.sample_size).toBe(TYPING_MAX_SAMPLE);
    expect(snap.interval_mean_ms).toBe(100);
  });

  it('caps each interval at 5000 ms so the stats fit the contract', () => {
    const snap = typed([0, 60_000, 120_000]).snapshot('password')!;
    expect(snap.interval_mean_ms).toBe(5000);
    expect(snap.interval_stdev_ms).toBe(0);
  });

  it('a clock step back reads as 0, never negative', () => {
    expect(typed([1000, 900, 950]).snapshot('password')!.interval_mean_ms).toBe(25);
  });

  it('a change adding more than one character is pasted', () => {
    const r = new CadenceRecorder();
    r.change(0, 1, 0);
    r.change(1, 9, 50);
    r.change(9, 10, 120);
    expect(r.pasted).toBe(true);
    expect(r.snapshot('password')!.pasted).toBe(true);
  });

  it('deleting is a change; the same length is not', () => {
    const r = new CadenceRecorder();
    r.change(0, 1, 0);
    r.change(1, 0, 100);
    r.change(0, 0, 150);
    r.change(0, 1, 300);
    expect(r.snapshot('password')).toMatchObject({ sample_size: 2, interval_mean_ms: 150 });
    r.reset();
    expect(r.snapshot('password')).toBeNull();
    expect(r.pasted).toBe(false);
  });

  it('the registry keeps the last entry per field for 5 minutes', () => {
    const reg = new TypingRegistry();
    const snap = typed([0, 100, 200]).snapshot('password');
    reg.commit(snap, 1000);
    reg.commit(null, 2000);
    expect(reg.latest('password', 1000 + TYPING_MAX_AGE_MS)).toEqual(snap);
    expect(reg.latest('password', 1001 + TYPING_MAX_AGE_MS)).toBeNull();
    expect(reg.latest('password', 999)).toBeNull();
    expect(reg.latest('pix_amount', 1000)).toBeNull();
    reg.clear();
    expect(reg.latest('password', 1000)).toBeNull();
  });

  it('intervalStats of nothing is null', () => {
    expect(intervalStats([])).toBeNull();
  });
});

describe('touch cadence (timestamps only)', () => {
  it('counts taps and describes the intervals', () => {
    const t = new TouchRecorder();
    [0, 200, 600].forEach((at) => t.tap(at));
    expect(t.snapshot(600)).toEqual({
      tap_count: 3,
      interval_mean_ms: 300,
      interval_stdev_ms: 100,
    });
  });

  it('fewer than 2 taps is no signal', () => {
    const t = new TouchRecorder();
    expect(t.snapshot(0)).toBeNull();
    t.tap(0);
    expect(t.snapshot(0)).toBeNull();
  });

  it('caps the count at 1000 and intervals at 10 s', () => {
    const t = new TouchRecorder();
    for (let i = 0; i < TOUCH_MAX_COUNT + 50; i++) t.tap(i * 20_000 > 0 ? i * 100 : 0);
    expect(t.snapshot(TOUCH_MAX_COUNT * 100)!.tap_count).toBe(TOUCH_MAX_COUNT);
    const slow = new TouchRecorder();
    slow.tap(0);
    slow.tap(60_000);
    expect(slow.snapshot(60_000)!.interval_mean_ms).toBe(10_000);
  });

  it('starts over after 5 minutes without a tap', () => {
    const t = new TouchRecorder();
    t.tap(0);
    t.tap(100);
    expect(t.snapshot(100 + TOUCH_IDLE_RESET_MS + 1)).toBeNull();
    t.tap(100 + TOUCH_IDLE_RESET_MS + 1);
    t.tap(100 + TOUCH_IDLE_RESET_MS + 51);
    expect(t.snapshot(100 + TOUCH_IDLE_RESET_MS + 51)).toMatchObject({ tap_count: 2 });
  });
});
