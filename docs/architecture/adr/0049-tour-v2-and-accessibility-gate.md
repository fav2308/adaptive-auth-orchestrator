# ADR-0049: Tour v2 for the redesigned screens, and an accessibility gate in CI
**Status:** Accepted · **Date:** 2026-12-18

## Context
Redesign step D8, the last one. Steps D1–D7 added screens and blocks that the guided tour
(ADR-0041) did not cover: the search and commands palette (ADR-0043), each role's overview
(ADR-0046), the customer history on a case (ADR-0044), the cost explorer (ADR-0047), the
decision explorer and trace (ADR-0045) and the policy viewer (ADR-0048). The redesign was also
meant to be accessible. Until now that was checked by hand, on screenshots.

## Decision
1. **`TOUR_VERSION` goes to 2**, so every operator sees each tour once more.
2. **Tours change as follows:**
   - **Home:** gains a step for the palette and one for the overview. The overview step is
     optional, so the tour still runs if the overview fails.
   - **Case:** gains the customer history.
   - **Showback:** gains the cost explorer.
   - **New tours**, the same for both roles: decisions, trace and policies.
   - **Help panel:** the new screens get one, with the product rules behind them.
3. **Accessibility gate.** `e2e/a11y.spec.ts` runs axe-core with the WCAG 2.2 A and AA rules:
   - **What it scans:** every screen of each role, in the dark and light themes, with every
     collapsed table view opened first.
   - **When it fails:** on any violation, whatever its impact. A table view or a tag's
     contrast counts as much as a form label.
   - **Where it runs:** in the `web` CI job, with the other browser tests.
4. **What the first audit found, now fixed:**
   - Tables that scroll sideways could not be reached by keyboard. They now sit in a
     `TableWrap`: a named region that takes focus.
   - The shortcut key drawn on the accent button lacked contrast.

## Consequences
- A new screen gets a tour, a help panel and a line in the audit, or a test fails. The tour
  test checks the first two; adding the screen to `e2e/a11y.spec.ts` is the third.
- axe catches about a third of WCAG issues. It does not replace a manual pass with a keyboard
  and a screen reader before a release.
