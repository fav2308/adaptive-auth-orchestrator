import { expect, test } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID } from "../test/fixtures.ts";

import { shortcutsReady } from "./ready";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    for (const role of ["analyst", "finops"]) {
      for (const screen of ["home", "reviews", "case", "showback", "decisions", "trace"]) {
        localStorage.setItem(`aao.tour.v2.${role}.${screen}`, "seen");
      }
    }
  });
});

test("finops: g d opens the decisions, a filter stays in the URL, a row opens its trace", async ({
  page,
}) => {
  await page.goto(FINOPS);
  await shortcutsReady(page);
  await page.keyboard.press("g");
  await page.keyboard.press("d");
  await expect(page).toHaveURL(/\/decisions$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Decisões");
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(3);

  await page.getByRole("combobox", { name: "Resultado" }).selectOption("manual_review");
  await page.getByRole("button", { name: "Filtrar" }).click();
  await expect(page).toHaveURL(/outcome=manual_review/);
  await expect(page.getByRole("link", { name: "Mais antigas" })).toHaveAttribute(
    "href",
    /outcome=manual_review.*before=41/,
  );

  await page.getByRole("link", { name: "Abrir o trace da decisão 3f1c2a9e" }).click();
  await expect(page).toHaveURL(new RegExp(`/decisions/${EVENT_ID}$`));
  const timeline = page.getByRole("list", { name: "Tempo de cada etapa da decisão" });
  await expect(timeline.getByRole("listitem")).toHaveCount(5);
  await expect(page.getByRole("region", { name: "Enriquecimento" })).toContainText("device_fingerprint");
});

test("analyst: the case links to its decision's trace", async ({ page }) => {
  await page.goto(`${ANALYST}/reviews/${EVENT_ID}`);
  await page.getByRole("link", { name: "Ver o trace desta decisão" }).click();
  await expect(page).toHaveURL(new RegExp(`/decisions/${EVENT_ID}$`));
  await expect(page.getByRole("heading", { level: 1 })).toContainText("3f1c2a9e");
});
