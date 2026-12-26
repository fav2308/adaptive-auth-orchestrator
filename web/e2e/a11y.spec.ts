import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID, LEGACY_APP_EVENT_ID, OTHER_EVENT_ID, SCENARIO_EVENT_ID } from "../test/fixtures.ts";

/**
 * Accessibility audit (axe-core, WCAG 2.2 A and AA) of every screen, per role and theme, with
 * every collapsed table view open. Any violation fails: a chart's table, a tag's contrast or a
 * landmark counts as much as a form label.
 */
const SCREENS = {
  analyst: [
    "/",
    "/reviews",
    `/reviews/${EVENT_ID}`,
    `/reviews/${OTHER_EVENT_ID}`,
    "/decisions",
    `/decisions/${EVENT_ID}`,
    "/decisions?origin=scenario",
    `/decisions/${SCENARIO_EVENT_ID}`,
    `/decisions/${LEGACY_APP_EVENT_ID}`,
    "/policies",
    "/glossary",
  ],
  finops: [
    "/",
    "/showback",
    "/decisions",
    `/decisions/${EVENT_ID}`,
    "/policies",
    "/glossary",
  ],
} as const;
const BASE = { analyst: ANALYST, finops: FINOPS } as const;
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

for (const role of ["analyst", "finops"] as const) {
  for (const theme of ["dark", "light"] as const) {
    for (const path of SCREENS[role]) {
      test(`${role} ${theme} ${path}: no WCAG 2.2 AA violation`, async ({
        page,
        context,
      }) => {
        await context.addCookies([
          { name: "aao_theme", value: theme, url: BASE[role] },
        ]);
        await page.addInitScript(() => {
          for (const screen of [
            "home",
            "reviews",
            "case",
            "showback",
            "decisions",
            "trace",
            "policies",
          ]) {
            for (const r of ["analyst", "finops"])
              localStorage.setItem(`aao.tour.v2.${r}.${screen}`, "seen");
          }
        });
        await page.goto(`${BASE[role]}${path}`);
        await page
          .locator('html[data-shortcuts="ready"]')
          .waitFor({ state: "attached" });
        await page.evaluate(() =>
          document.querySelectorAll("details").forEach((d) => (d.open = true)),
        );
        const { violations } = await new AxeBuilder({ page })
          .withTags(TAGS)
          .analyze();
        const report = violations.map(
          (v) =>
            `${v.id} (${v.impact}): ${v.nodes
              .map((n) => n.target.join(" "))
              .slice(0, 5)
              .join(" | ")}`,
        );
        expect(report).toEqual([]);
      });
    }
  }
}
