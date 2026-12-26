/**
 * The explorer's filters as the URL carries them (ADR-0045). Every value is checked here with
 * the API's own patterns, so a hand-edited URL never reaches the API malformed: a bad value
 * is dropped, as if it was not there.
 */

export const USE_CASES = ["login", "pix", "credit_request"] as const;
export const OUTCOMES = ["allow", "step_up", "manual_review", "deny"] as const;
export const WINDOWS = ["1h", "24h", "7d", "30d"] as const;
/** Where the event came from (ADR-0052): the app's sensors, its demo panel, or no app signals. */
export const ORIGINS = ["app", "scenario", "other"] as const;
export type Window = (typeof WINDOWS)[number];

const HOURS: Record<Window, number> = { "1h": 1, "24h": 24, "7d": 168, "30d": 720 };
const SLUG = /^[a-z0-9][a-z0-9_.-]{0,63}$/;
const CENTER = /^[A-Za-z0-9_.-]{1,64}$/;
const CODE = /^[A-Z0-9_]{1,64}$/;

export interface DecisionFilters {
  use_case?: (typeof USE_CASES)[number];
  outcome?: (typeof OUTCOMES)[number];
  consumer_id?: string;
  cost_center?: string;
  reason_code?: string;
  min_score?: number;
  max_score?: number;
  window?: Window;
  origin?: (typeof ORIGINS)[number];
  before?: number;
}

type Params = Record<string, string | string[] | undefined>;

function one(params: Params, name: string): string | undefined {
  const value = params[name];
  const text = typeof value === "string" ? value.trim() : undefined;
  return text ? text : undefined;
}

function score(text: string | undefined): number | undefined {
  if (text === undefined || !/^\d{1,3}$/.test(text)) return undefined;
  const value = Number(text);
  return value <= 100 ? value : undefined;
}

function pick<T extends string>(options: readonly T[], text: string | undefined): T | undefined {
  return options.find((option) => option === text);
}

export function filtersFrom(params: Params): DecisionFilters {
  const filters: DecisionFilters = {};
  const useCase = pick(USE_CASES, one(params, "use_case"));
  if (useCase) filters.use_case = useCase;
  const outcome = pick(OUTCOMES, one(params, "outcome"));
  if (outcome) filters.outcome = outcome;
  const consumer = one(params, "consumer_id");
  if (consumer && SLUG.test(consumer)) filters.consumer_id = consumer;
  const center = one(params, "cost_center");
  if (center && CENTER.test(center)) filters.cost_center = center;
  const code = one(params, "reason_code")?.toUpperCase();
  if (code && CODE.test(code)) filters.reason_code = code;
  let low = score(one(params, "min_score"));
  let high = score(one(params, "max_score"));
  if (low !== undefined && high !== undefined && low > high) [low, high] = [high, low];
  if (low !== undefined) filters.min_score = low;
  if (high !== undefined) filters.max_score = high;
  const window = pick(WINDOWS, one(params, "window"));
  if (window) filters.window = window;
  const origin = pick(ORIGINS, one(params, "origin"));
  if (origin) filters.origin = origin;
  const before = one(params, "before");
  if (before && /^\d{1,18}$/.test(before) && Number(before) >= 1) filters.before = Number(before);
  return filters;
}

/** The dashboard's own URL for these filters (the window stays a name, not a time). */
export function filtersQuery(filters: DecisionFilters): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(filters)) {
    if (value !== undefined) query.set(name, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

/** The API's query: the window becomes `since`, counted back from `now`. */
export function apiQuery(filters: DecisionFilters, now: Date, limit: number): string {
  const { window, ...rest } = filters;
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(rest)) {
    if (value !== undefined) query.set(name, String(value));
  }
  if (window) query.set("since", new Date(now.getTime() - HOURS[window] * 3_600_000).toISOString());
  query.set("limit", String(limit));
  return `?${query}`;
}

export function hasFilters(filters: DecisionFilters): boolean {
  return Object.entries(filters).some(([name, value]) => name !== "before" && value !== undefined);
}
