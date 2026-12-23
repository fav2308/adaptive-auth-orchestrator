import { SESSION_MAX_LIFETIME_MS, SessionManager } from './session';

const INFO = {
  token: 't',
  idle_timeout_seconds: 600,
  handle: 'ana',
  first_name: 'Ana',
  password_set: true,
};

describe('SessionManager', () => {
  it('ends after the idle timeout', () => {
    const now = { t: 0 };
    const s = new SessionManager(() => now.t);
    const ended: string[] = [];
    s.subscribe((r) => ended.push(r));
    s.start(INFO);
    now.t = 599_999;
    expect(s.current?.token).toBe('t');
    expect(s.msUntilExpiry()).toBe(1);
    now.t = 600_000;
    expect(s.current).toBeNull();
    expect(ended).toEqual(['idle']);
  });

  it('activity keeps it alive until the absolute lifetime (12 h)', () => {
    const now = { t: 0 };
    const s = new SessionManager(() => now.t);
    s.start(INFO);
    const ended: string[] = [];
    s.subscribe((r) => ended.push(r));
    while (now.t < SESSION_MAX_LIFETIME_MS - 300_000) {
      now.t += 300_000;
      s.touch();
    }
    expect(s.current).not.toBeNull();
    now.t = SESSION_MAX_LIFETIME_MS;
    s.touch();
    expect(s.expiredReason()).toBe('lifetime');
    expect(s.current).toBeNull();
    expect(ended).toEqual(['lifetime']);
  });

  it('ends once, and unsubscribes', () => {
    const s = new SessionManager(() => 0);
    const listener = jest.fn();
    const off = s.subscribe(listener);
    s.start(INFO);
    s.end('logout');
    s.end('logout');
    expect(listener).toHaveBeenCalledTimes(1);
    off();
    s.start(INFO);
    s.end('logout');
    expect(listener).toHaveBeenCalledTimes(1);
    expect(s.msUntilExpiry()).toBeNull();
    s.touch();
    expect(s.current).toBeNull();
  });
});
