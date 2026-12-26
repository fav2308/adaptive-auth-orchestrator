import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { ANALYST } from "../playwright.config";
import { LEGACY_APP_EVENT_ID, SCENARIO_EVENT_ID } from "../test/fixtures.ts";

/**
 * QA of step 5.8 (ADR-0052): the DEMO badge and the App signals panel in English, axe-clean in
 * both themes (a11y.spec.ts covers pt-BR only), and no signal value in the page's HTML.
 */
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const SCREENS = [
  "/decisions?origin=scenario",
  `/decisions/${SCENARIO_EVENT_ID}`,
  `/decisions/${LEGACY_APP_EVENT_ID}`,
];

for (const theme of ["dark", "light"] as const) {
  for (const path of SCREENS) {
    test(`en-US ${theme} ${path}: no WCAG 2.2 AA violation`, async ({ page, context }) => {
      await context.addCookies([
        { name: "aao_theme", value: theme, url: ANALYST },
        { name: "aao_locale", value: "en-US", url: ANALYST },
      ]);
      await page.addInitScript(() => {
        for (const screen of ["home", "decisions", "trace"])
          localStorage.setItem(`aao.tour.v2.analyst.${screen}`, "seen");
      });
      await page.goto(`${ANALYST}${path}`);
      await page.locator('html[data-shortcuts="ready"]').waitFor({ state: "attached" });
      const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
    });
  }
}

test("analyst in English: DEMO badge as text, the note and the App signals panel", async ({ page, context }) => {
  await context.addCookies([{ name: "aao_locale", value: "en-US", url: ANALYST }]);
  await page.addInitScript(() => {
    for (const screen of ["home", "decisions", "trace"]) localStorage.setItem(`aao.tour.v2.analyst.${screen}`, "seen");
  });
  await page.goto(`${ANALYST}/decisions?origin=scenario`);
  await expect(page.getByRole("combobox", { name: "Origin" })).toHaveValue("scenario");
  await expect(page.getByRole("table").getByText("DEMO · new_wifi")).toBeVisible();

  const response = await page.goto(`${ANALYST}/decisions/${SCENARIO_EVENT_ID}`);
  await expect(page.getByTestId("demo-badge")).toHaveText("DEMO · new_wifi");
  await expect(page.getByRole("note")).toContainText("Kept out of learning");
  const app = page.getByRole("region", { name: "App signals" });
  await expect(app).toContainText("WIFI_NEW_NETWORK");
  await expect(app).toContainText("Wi-Fi network the customer has not used in the last 90 days");
  await expect(app.getByTestId("app-sections")).toContainText("Touchnot sent");
  await expect(app.getByTestId("app-sections")).toContainText("Location permissiongranted");
  const html = (await response?.text()) ?? "";
  for (const leaked of ["wifi:", "geohash", "cadence_z", "interval_mean", "networks_90d"]) {
    expect(html, leaked).not.toContain(leaked);
  }
});
