import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";

import type { TourLabels } from "./GuidedTour";

/**
 * The guided tour of each screen, per role (ADR-0041). A step points at an element by its
 * `data-tour` marker; a step without one is a centered popover. The texts live in the
 * dictionaries (`tour.steps`), so both languages say the same thing.
 *
 * Bump TOUR_VERSION when a tour's content changes: everyone sees the new tour once.
 */
export const TOUR_VERSION = 2;

export type TourScreen =
  | "home"
  | "reviews"
  | "case"
  | "showback"
  | "decisions"
  | "trace"
  | "policies";
export type TourStepId = keyof Messages["tour"]["steps"];

export interface TourStepDef {
  id: TourStepId;
  /** The `data-tour` value of the element to highlight. */
  anchor?: string;
  /** Shown only when its element is on the page (e.g. a deadline the case may not have). */
  optional?: boolean;
}

/** Screens both roles reach, with the same tour (ADR-0045, ADR-0048). */
const SHARED: Partial<Record<TourScreen, TourStepDef[]>> = {
  decisions: [
    { id: "decisionsFilters", anchor: "filters" },
    { id: "decisionsList", anchor: "decisions", optional: true },
    { id: "help", anchor: "help" },
  ],
  trace: [
    { id: "traceKpis", anchor: "trace-kpis" },
    { id: "timeline", anchor: "timeline" },
    { id: "help", anchor: "help" },
  ],
  policies: [
    { id: "policyShadow", anchor: "shadow", optional: true },
    { id: "policyUseCases", anchor: "use-cases" },
    { id: "policyRules", anchor: "rules" },
    { id: "help", anchor: "help" },
  ],
};

export const TOURS: Record<OperatorRole, Partial<Record<TourScreen, TourStepDef[]>>> = {
  analyst: {
    home: [
      { id: "welcomeAnalyst" },
      { id: "identity", anchor: "identity" },
      { id: "palette", anchor: "palette" },
      { id: "language", anchor: "language-switch" },
      { id: "overviewAnalyst", anchor: "overview", optional: true },
      { id: "cardQueue", anchor: "card-queue" },
      { id: "help", anchor: "help" },
    ],
    reviews: [
      { id: "queue", anchor: "queue", optional: true },
      { id: "deadline", anchor: "deadline", optional: true },
      { id: "help", anchor: "help" },
    ],
    case: [
      { id: "caseDeadline", anchor: "case-deadline", optional: true },
      { id: "facts", anchor: "facts" },
      { id: "reasons", anchor: "reasons" },
      { id: "history", anchor: "history", optional: true },
      { id: "opinion", anchor: "opinion" },
      { id: "verdict", anchor: "verdict" },
    ],
    ...SHARED,
  },
  finops: {
    home: [
      { id: "welcomeFinops" },
      { id: "identity", anchor: "identity" },
      { id: "palette", anchor: "palette" },
      { id: "language", anchor: "language-switch" },
      { id: "overviewFinops", anchor: "overview", optional: true },
      { id: "cardShowback", anchor: "card-showback" },
      { id: "cardBudgets", anchor: "card-budgets" },
      { id: "cardLlm", anchor: "card-llm" },
      { id: "help", anchor: "help" },
    ],
    showback: [
      { id: "period", anchor: "period" },
      { id: "totals", anchor: "totals" },
      { id: "explorer", anchor: "explorer", optional: true },
      { id: "matrix", anchor: "matrix", optional: true },
      { id: "budgets", anchor: "budgets", optional: true },
      { id: "lines", anchor: "lines", optional: true },
      { id: "export", anchor: "export" },
      { id: "llm", anchor: "llm" },
    ],
    ...SHARED,
  },
};

export interface TourStep {
  anchor: string | null;
  optional: boolean;
  title: string;
  body: string;
}

/** The steps of a screen's tour in the reader's language; empty when the screen has none. */
export function tourSteps(role: OperatorRole, screen: TourScreen, t: Messages): TourStep[] {
  return (TOURS[role][screen] ?? []).map((step) => ({
    anchor: step.anchor ?? null,
    optional: step.optional ?? false,
    title: t.tour.steps[step.id].title,
    body: t.tour.steps[step.id].body,
  }));
}

/** Where "this role saw this screen's tour" is kept, per tour version. */
export function tourStorageKey(role: OperatorRole, screen: TourScreen): string {
  return `aao.tour.v${TOUR_VERSION}.${role}.${screen}`;
}

/** The CSS selector of a `data-tour` anchor. */
export function anchorSelector(anchor: string): string {
  return `[data-tour="${anchor}"]`;
}

/** The tour's button and popover labels in the reader's language. */
export function tourLabels(t: Messages): TourLabels {
  const { start, startLabel, next, prev, done, close, progress } = t.tour;
  return { start, startLabel, next, prev, done, close, progress };
}
