import { expect, test } from "@playwright/test";

import { FINOPS } from "../playwright.config";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    for (const screen of ["home", "showback"]) {
      localStorage.setItem(`aao.tour.v1.finops.${screen}`, "seen");
    }
  });
});

test("finops: the cost explorer shows the days, the forecast and the cost per item", async ({
  page,
}) => {
  await page.goto(`${FINOPS}/showback`);
  await expect(page.getByRole("heading", { name: "Explorador de custos" })).toBeVisible();
  await expect(page.getByText("Estourou em 02/12")).toBeVisible();
  await expect(page.getByText("Dentro do orçamento").first()).toBeVisible();
  const items = page.getByRole("table", { name: "Custo por item" });
  await expect(items.getByRole("row", { name: /face_match/ })).toContainText("R$ 7,0000");

  await page.getByText("Ver os números em tabela").first().click();
  const daily = page.getByRole("table", { name: "Gasto por dia, por categoria" });
  await expect(daily.getByRole("row").nth(1)).toContainText("01/12");
  // The rest of the showback stays below the explorer.
  await expect(page.locator('[data-tour="budgets"]')).toBeVisible();
});
