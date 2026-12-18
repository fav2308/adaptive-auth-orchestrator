import { expect, test } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID } from "../test/fixtures.ts";

test.beforeEach(async ({ page }) => {
  // These checks are about the overview, not the tour: mark every tour as seen.
  await page.addInitScript(() => {
    for (const role of ["analyst", "finops"]) {
      for (const screen of ["home", "reviews", "case", "showback"]) {
        localStorage.setItem(`aao.tour.v1.${role}.${screen}`, "seen");
      }
    }
  });
});

test("analyst: the home page shows the queue and opens the next case", async ({ page }) => {
  await page.goto(ANALYST);
  await expect(page.getByRole("heading", { level: 1, name: "Visão geral" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fila agora" })).toBeVisible();
  await expect(page.getByText("Concordância com o agente")).toBeVisible();
  await expect(page.getByText("75%")).toBeVisible();
  // The shortcuts of the role stay below, for the guided tour.
  await expect(page.locator('[data-tour="card-queue"]')).toBeVisible();

  await page.getByRole("link", { name: EVENT_ID.slice(0, 8) }).click();
  await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
});

test("finops: the home page shows the North Star and the month's pace", async ({ page }) => {
  await page.goto(FINOPS);
  await expect(page.getByText("Autenticações seguras por real")).toBeVisible();
  await expect(page.getByText(/7 autenticações seguras/)).toBeVisible();
  await expect(page.getByText(/Ritmo do orçamento/)).toBeVisible();
  await page.getByText("Ver os números em tabela").first().click();
  await expect(page.getByRole("cell", { name: /R\$\s20,0000/ })).toBeVisible();
  await expect(page.locator('[data-tour="card-showback"]')).toBeVisible();

  await page.getByRole("link", { name: "Abrir o showback" }).click();
  await expect(page).toHaveURL(/\/showback$/);
});
