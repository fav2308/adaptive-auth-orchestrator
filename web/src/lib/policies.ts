/**
 * Pure helpers of the read-only policy viewer (ADR-0048): the rows of a use case's band table,
 * what a shadow version changes besides the score ranges, and each policy-wide rule in words.
 */
import { format, type Locale, type Messages } from "@/i18n/messages";

import { formatBRL } from "./format";
import type {
  BandView,
  OutcomeView,
  PolicyView,
  RuleView,
  UseCaseView,
} from "./types";

/** A score range with one outcome in the policy and one after the floor. */
export interface BandRow {
  from_score: number;
  to_score: number;
  policy: OutcomeView;
  effective: OutcomeView;
  /** The security floor made this range stricter than the policy says. */
  raised: boolean;
}

function specAt(bands: BandView[], score: number): OutcomeView {
  const band = bands.find((b) => score >= b.from_score && score <= b.to_score);
  if (!band) throw new Error(`no band covers score ${score}`);
  return band.spec;
}

function sameOutcome(a: OutcomeView | null, b: OutcomeView | null): boolean {
  return a?.outcome === b?.outcome && a?.assurance === b?.assurance;
}

/** The policy's bands and the effective ones on the same breakpoints, low score first. */
export function bandRows(policy: BandView[], effective: BandView[]): BandRow[] {
  const starts = [
    ...new Set([...policy, ...effective].map((b) => b.from_score)),
  ].sort((a, b) => a - b);
  const last = Math.max(...policy.map((b) => b.to_score));
  return starts.map((from, i) => {
    const next = starts[i + 1];
    const to = next === undefined ? last : next - 1;
    const p = specAt(policy, from);
    const e = specAt(effective, from);
    return {
      from_score: from,
      to_score: to,
      policy: p,
      effective: e,
      raised: !sameOutcome(p, e),
    };
  });
}

/** The settings of a use case a shadow version can change, besides the bands. */
export const USE_CASE_SETTINGS = [
  "min_confidence",
  "on_degraded",
  "high_value_from_brl",
  "high_value_min_assurance",
  "high_value_on_degraded",
] as const;
export type UseCaseSetting = (typeof USE_CASE_SETTINGS)[number];

export interface SettingChange {
  use_case: string;
  setting: UseCaseSetting;
  active: UseCaseView;
  shadow: UseCaseView;
}

export type RuleChange =
  | { change: "added"; name: string; shadow: RuleView }
  | { change: "removed"; name: string; active: RuleView }
  | { change: "changed"; name: string; active: RuleView; shadow: RuleView };

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Per use case, the fail-safe and high-value settings that differ in the shadow version. */
export function settingChanges(
  active: PolicyView,
  shadow: PolicyView,
): SettingChange[] {
  const changes: SettingChange[] = [];
  for (const a of active.use_cases) {
    const s = shadow.use_cases.find((u) => u.use_case === a.use_case);
    if (!s) continue;
    for (const setting of USE_CASE_SETTINGS) {
      if (!same(a[setting], s[setting])) {
        changes.push({ use_case: a.use_case, setting, active: a, shadow: s });
      }
    }
  }
  return changes;
}

/** Policy-wide rules the shadow version adds, removes or sets differently. */
export function ruleChanges(
  active: RuleView[],
  shadow: RuleView[],
): RuleChange[] {
  const changes: RuleChange[] = [];
  for (const a of active) {
    const s = shadow.find((r) => r.name === a.name);
    if (!s) changes.push({ change: "removed", name: a.name, active: a });
    else if (!same(a.settings, s.settings)) {
      changes.push({ change: "changed", name: a.name, active: a, shadow: s });
    }
  }
  for (const s of shadow) {
    if (!active.some((r) => r.name === s.name)) {
      changes.push({ change: "added", name: s.name, shadow: s });
    }
  }
  return changes;
}

export function labelOfUseCase(useCase: string, t: Messages): string {
  return (t.showback.useCase as Record<string, string>)[useCase] ?? useCase;
}

/** "Pedir autenticação · garantia Alta"; the assurance only when it asks for one. */
export function outcomeText(view: OutcomeView, t: Messages): string {
  const outcome = t.case.outcome[view.outcome];
  return view.assurance === "none"
    ? outcome
    : format(t.policies.withAssurance, {
        outcome,
        assurance: t.case.assurance[view.assurance],
      });
}

function listUseCases(value: unknown, t: Messages, locale: Locale): string {
  const list = Array.isArray(value)
    ? value.map((v) => labelOfUseCase(String(v), t))
    : [];
  return new Intl.ListFormat(locale, { type: "conjunction" }).format(list);
}

type RuleName = keyof Messages["policies"]["rules"]["names"];

function isKnown(name: string, t: Messages): name is RuleName {
  return name in t.policies.rules.names;
}

/** A rule's name for people; an unknown rule keeps its recorded name. */
export function ruleTitle(rule: RuleView, t: Messages): string {
  return isKnown(rule.name, t) ? t.policies.rules.names[rule.name] : rule.name;
}

/** What the rule does, in one sentence; an unknown rule shows its settings as recorded. */
export function ruleText(rule: RuleView, t: Messages, locale: Locale): string {
  const s = rule.settings;
  const r = t.policies.rules.text;
  switch (rule.name) {
    case "new_account_pix_limit":
      return format(r.new_account_pix_limit, {
        days: String(s.max_account_age_days),
        hours: String(s.window_hours),
        limit: formatBRL(String(s.limit_brl), locale),
      });
    case "face_enrollment":
      return format(r.face_enrollment, {
        useCases: listUseCases(s.manual_review_without_face, t, locale),
      });
    case "face_instead_of_review":
      return format(r.face_instead_of_review, {
        useCases: listUseCases(s.use_cases, t, locale),
      });
    case "bureau_selfie":
      return format(r.bureau_selfie, {
        useCases: listUseCases(s.use_cases, t, locale),
      });
    case "sim_check":
      return format(r.sim_check, { days: String(s.max_days) });
    case "otp_suspension":
      return format(r.otp_suspension, {
        useCases: listUseCases(s.on_face_failure, t, locale),
      });
    default:
      return JSON.stringify(s);
  }
}
