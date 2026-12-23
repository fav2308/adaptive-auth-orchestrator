import type { Locale } from '../i18n';

/** Short date for lists (22/12/2026 · 12/22/2026); the ISO date if Intl is missing. */
export function formatShortDate(iso: string, locale: Locale): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  try {
    return new Intl.DateTimeFormat(locale, {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    }).format(date);
  } catch {
    return date.toISOString().slice(0, 10);
  }
}

/** Hours and minutes in the phone's time zone (14:52 · 2:52 PM). */
export function formatTime(iso: string | number, locale: Locale): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return String(iso);
  try {
    return new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(date);
  } catch {
    return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
  }
}

/** Date and time for a receipt (23/12/2026, 14:52). */
export function formatDateTime(iso: string, locale: Locale): string {
  return `${formatShortDate(iso, locale)}, ${formatTime(iso, locale)}`;
}

/** "today", "yesterday" or the short date, for a list's day headers (phone's time zone). */
export function dayOf(iso: string, now: number): 'today' | 'yesterday' | 'other' {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'other';
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const day = 24 * 60 * 60 * 1000;
  const t = date.getTime();
  if (t >= start.getTime() && t < start.getTime() + day) return 'today';
  if (t >= start.getTime() - day && t < start.getTime()) return 'yesterday';
  return 'other';
}
