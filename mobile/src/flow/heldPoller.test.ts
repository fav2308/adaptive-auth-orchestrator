import { BankApiError } from '../api/errors';
import type { Operation } from '../api/types';
import { HeldPoller, isFinal, nextDelay, POLL_FIRST_MS, POLL_MAX_MS } from './heldPoller';

const HELD: Operation = {
  operation_id: 'op-1',
  kind: 'pix',
  status: 'in_review',
  amount_brl: '3500.00',
  created_at: '2026-12-23T14:22:00Z',
  review_deadline: '2026-12-23T14:52:00Z',
  result: null,
  details: { recipient_name: 'Ana P.' },
};

describe('held Pix polling', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('backs off 5 s, 10 s, 20 s, then 30 s at most', () => {
    const delays = [POLL_FIRST_MS];
    for (let i = 0; i < 4; i++) delays.push(nextDelay(delays.at(-1)!, POLL_MAX_MS));
    expect(delays).toEqual([5000, 10000, 20000, 30000, 30000]);
  });

  it('reads until the review is final, then stops', async () => {
    const reads = [HELD, HELD, { ...HELD, status: 'completed', result: 'released' } as Operation];
    const read = jest.fn(async () => reads.shift()!);
    const onRead = jest.fn();
    const poller = new HeldPoller({ read, onRead });
    const done = poller.run();
    await jest.advanceTimersByTimeAsync(4999);
    expect(read).not.toHaveBeenCalled();
    await jest.advanceTimersByTimeAsync(1);
    expect(read).toHaveBeenCalledTimes(1);
    await jest.advanceTimersByTimeAsync(10000);
    expect(read).toHaveBeenCalledTimes(2);
    await jest.advanceTimersByTimeAsync(20000);
    expect(await done).toBe('final');
    expect(onRead).toHaveBeenCalledTimes(3);
    await jest.advanceTimersByTimeAsync(120000);
    expect(read).toHaveBeenCalledTimes(3);
  });

  it('a network error is not a stop: it says so and reads again later', async () => {
    const read = jest
      .fn<Promise<Operation>, []>()
      .mockRejectedValueOnce(new BankApiError('network'))
      .mockResolvedValueOnce({ ...HELD, status: 'denied', result: 'expired' });
    const onError = jest.fn();
    const done = new HeldPoller({ read, onRead: jest.fn(), onError, firstMs: 10, maxMs: 10 }).run();
    await jest.advanceTimersByTimeAsync(20);
    expect(await done).toBe('final');
    expect(onError).toHaveBeenCalledTimes(1);
  });

  it('stops when the session ends (401) or the Pix is not there (404)', async () => {
    const ended = new HeldPoller({
      read: async () => {
        throw new BankApiError('http', 401, 'SESSION_EXPIRED');
      },
      onRead: jest.fn(),
      firstMs: 1,
    }).run();
    const gone = new HeldPoller({
      read: async () => {
        throw new BankApiError('http', 404, 'OPERATION_NOT_FOUND');
      },
      onRead: jest.fn(),
      firstMs: 1,
    }).run();
    await jest.advanceTimersByTimeAsync(1);
    expect(await ended).toBe('session_ended');
    expect(await gone).toBe('gone');
  });

  it('stop() ends the wait at once and drops a read in flight', async () => {
    const read = jest.fn(async () => HELD);
    const onRead = jest.fn();
    const poller = new HeldPoller({ read, onRead });
    const done = poller.run();
    poller.stop();
    expect(await done).toBe('stopped');
    expect(read).not.toHaveBeenCalled();

    let release: (op: Operation) => void = () => undefined;
    const slow = new HeldPoller({
      read: () => new Promise<Operation>((r) => (release = r)),
      onRead,
      firstMs: 1,
    });
    const running = slow.run();
    await jest.advanceTimersByTimeAsync(1);
    slow.stop();
    release(HELD);
    expect(await running).toBe('stopped');
    expect(onRead).not.toHaveBeenCalled();

    let fail: (e: unknown) => void = () => undefined;
    const failing = new HeldPoller({
      read: () => new Promise<Operation>((_r, reject) => (fail = reject)),
      onRead,
      firstMs: 1,
    });
    const failingRun = failing.run();
    await jest.advanceTimersByTimeAsync(1);
    failing.stop();
    fail(new BankApiError('network'));
    expect(await failingRun).toBe('stopped');
  });

  it('poke() reads now (back to the foreground)', async () => {
    const read = jest.fn(async () => ({ ...HELD, status: 'completed' }) as Operation);
    const poller = new HeldPoller({ read, onRead: jest.fn() });
    const done = poller.run();
    await jest.advanceTimersByTimeAsync(10);
    poller.poke();
    expect(await done).toBe('final');
    expect(read).toHaveBeenCalledTimes(1);
  });

  it('final means completed or denied', () => {
    expect(isFinal({ ...HELD, status: 'completed' })).toBe(true);
    expect(isFinal({ ...HELD, status: 'denied' })).toBe(true);
    expect(isFinal(HELD)).toBe(false);
    expect(isFinal({ ...HELD, status: 'awaiting_challenge' })).toBe(false);
  });
});
