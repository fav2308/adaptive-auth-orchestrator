# ADR-0041: Guided tour per role, "How it works" panels and a glossary in the dashboard
**Status:** Accepted · **Date:** 2026-12-17

## Context
The product owner asked for an in-app guide that shows each role how to use the dashboard,
what each screen does and which product decisions stand behind it (Phase 4 plan, step 6).
The roles are the fraud analyst and FinOps (ADR-0038), each on its own dashboard instance
(ADR-0040).

## Decision
1. **driver.js** (MIT, no dependencies, pinned) draws the tour. It highlights an element,
   shows a popover with progress, and handles the keyboard (arrows to move, Esc to leave)
   and focus. Writing this ourselves would cost more than the dependency.
2. **One tour per screen and role** (`web/src/tour/tours.ts`):
   - analyst: home, review queue, case;
   - finops: home, showback.

   A step points at an element by its `data-tour` marker. A step without a marker is a
   centered popover. An optional step (an element the page may not have, such as a case
   deadline) is left out when its element is missing. A required step whose element is
   missing is shown centered rather than lost.
3. **It opens by itself on a role's first visit to a screen.** "Seen" is kept in the
   browser's `localStorage`, under `aao.tour.v<TOUR_VERSION>.<role>.<screen>`. Finishing the
   tour, or skipping it (Esc, the close button), marks it seen. Bumping `TOUR_VERSION` shows
   changed tours once more. No server state: nothing about the operator is stored. If storage
   is unavailable, the tour opens again, which is harmless.
4. **A "Guided tour" button** next to the role's navigation replays the current screen's
   tour. With `prefers-reduced-motion`, the tour has no animation.
5. **A "How it works" panel per screen** and a **glossary page** (`/glossary`, in both roles'
   navigation). The glossary is readable even when the API is down.
6. **The texts come only from the PRD and the ADRs**:
   - the review deadline (ADR-0034);
   - the agent's opinion as a suggestion and the verdict as final (ADR-0021);
   - cost attribution to the trigger, `price_version` and append-only cost events (ADR-0003);
   - budget alerts at 80% and 100% that never change a decision (ADR-0012);
   - LLM cost and `risk-platform` (ADR-0018, ADR-0021).

   They live in both dictionaries like every other text. The product owner reviews the
   wording.
7. **Tests**:
   - Vitest renders each screen and checks that every anchor of its tour is on the page, in
     both languages, and that every step has its text.
   - Playwright (`npm run e2e`, CI job `web`) walks both roles' tours in a real browser, with
     the keyboard, against a mock operator API (`web/e2e/mock-ops-api.ts`) that serves the
     unit tests' SYNTHETIC fixtures. It runs the production build, one dashboard per role.

## Consequences
+ A new operator learns the screens and the rules behind them without leaving the dashboard.
+ The anchors are tested, so a refactor that drops a `data-tour` marker fails CI.
− One more runtime dependency (driver.js) and a browser download in CI (Playwright's
  Chromium).
− "Seen" is per browser, not per operator: a new browser shows the tours again.
