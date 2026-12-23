/**
 * The Pix limit period in force (bank `period_at`): night from 20h to 6h, Brasília time.
 * Brasília has no daylight saving time since 2019, so it is a fixed UTC−3 here (no time-zone
 * database is needed on the phone).
 */
export type Period = 'day' | 'night';

const BRASILIA_OFFSET_H = -3;

export function brasiliaHour(now: number): number {
  return (new Date(now).getUTCHours() + 24 + BRASILIA_OFFSET_H) % 24;
}

export function periodAt(now: number): Period {
  const hour = brasiliaHour(now);
  return hour >= 20 || hour < 6 ? 'night' : 'day';
}

/** How long a held Pix may wait (ADR-0034): 30 minutes by day, 60 at night. */
export function reviewMinutes(period: Period): number {
  return period === 'night' ? 60 : 30;
}

/** New accounts: Pix that add up to more than this in 24 h go to review (ADR-0028, BRL cents). */
export const NEW_ACCOUNT_REVIEW_CENTS = 300000;
