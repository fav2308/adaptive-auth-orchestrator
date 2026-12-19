import { expect, test } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { shortcutsReady } from "./ready";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    for (const role of ["analyst", "finops"]) {
      for (const screen of ["home", "policies"]) {
        localStorage.setItem(`aao.tour.v2.${role}.${screen}`, "seen");
      }
    }
  });
});

test("analyst: the policy viewer shows the bands with the floor and what the shadow changes", async ({
  page,
}) => {
  await page.goto(`${ANALYST}/`);
  await shortcutsReady(page);
  await page.keyboard.press("g");
  await page.keyboard.press("p");
  await expect(page).toHaveURL(/\/policies$/);
  await expect(
    page.getByRole("heading", { level: 1, name: "Políticas" }),
  ).toBeVisible();
  await expect(page.getByText(/Somente leitura/)).toBeVisible();

  const pix = page.getByRole("region", { name: "Pix", exact: true });
  await expect(
    pix.getByRole("img", { name: /Faixas de score de Pix/ }),
  ).toBeVisible();
  await pix.getByText("Ver os números em tabela").click();
  await expect(pix.getByRole("row").nth(1)).toContainText("piso");

  const shadow = page.getByRole("region", { name: /sombra policy-v5/ });
  await expect(shadow.getByRole("table")).toContainText("30–49");
  // Read-only: nothing here records or changes a policy.
  await expect(
    page
      .locator(".policy-grid, .policy-shadow, .policy-rules")
      .getByRole("button"),
  ).toHaveCount(0);
});

test("finops: the policies are in the sidebar too", async ({ page }) => {
  await page.goto(`${FINOPS}/`);
  await page.getByRole("link", { name: "Políticas" }).click();
  await expect(page).toHaveURL(/\/policies$/);
  await expect(
    page.getByRole("heading", { name: "Regras gerais da política" }),
  ).toBeVisible();
});
