/**
 * The session lives in memory only (never on disk). It ends on the bank's idle timeout
 * (`idle_timeout_seconds`, 10 minutes) or the absolute lifetime (12 hours,
 * `BANK_SESSION_MAX_HOURS`), whichever comes first, and on a 401 from the bank.
 */
import type { SessionInfo } from './types';

export const SESSION_MAX_LIFETIME_MS = 12 * 60 * 60 * 1000;

export type EndReason = 'idle' | 'lifetime' | 'expired' | 'unauthenticated' | 'logout';

export interface ActiveSession {
  token: string;
  handle: string;
  firstName: string;
  passwordSet: boolean;
  idleTimeoutMs: number;
  startedAt: number;
  lastActivityAt: number;
}

type Listener = (reason: EndReason) => void;

export class SessionManager {
  private session: ActiveSession | null = null;
  private readonly listeners = new Set<Listener>();

  constructor(
    private readonly clock: () => number = Date.now,
    private readonly maxLifetimeMs: number = SESSION_MAX_LIFETIME_MS,
  ) {}

  start(info: SessionInfo): ActiveSession {
    const now = this.clock();
    this.session = {
      token: info.token,
      handle: info.handle,
      firstName: info.first_name,
      passwordSet: info.password_set,
      idleTimeoutMs: Math.max(0, info.idle_timeout_seconds) * 1000,
      startedAt: now,
      lastActivityAt: now,
    };
    return this.session;
  }

  /** The live session, or null. An expired one is ended (and listeners told) on read. */
  get current(): ActiveSession | null {
    const reason = this.expiredReason();
    if (reason) this.end(reason);
    return this.session;
  }

  /** Why the session can no longer be used, without ending it. */
  expiredReason(): EndReason | null {
    const s = this.session;
    if (!s) return null;
    const now = this.clock();
    if (now - s.lastActivityAt >= s.idleTimeoutMs) return 'idle';
    if (now - s.startedAt >= this.maxLifetimeMs) return 'lifetime';
    return null;
  }

  /** Milliseconds until the session ends on its own, or null without a session. */
  msUntilExpiry(): number | null {
    const s = this.session;
    if (!s) return null;
    const now = this.clock();
    const idle = s.lastActivityAt + s.idleTimeoutMs - now;
    const lifetime = s.startedAt + this.maxLifetimeMs - now;
    return Math.max(0, Math.min(idle, lifetime));
  }

  /** After a request the bank accepted with this session (the bank touches it too). */
  touch(): void {
    if (this.session) this.session = { ...this.session, lastActivityAt: this.clock() };
  }

  end(reason: EndReason): void {
    if (!this.session) return;
    this.session = null;
    for (const listener of this.listeners) listener(reason);
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }
}
