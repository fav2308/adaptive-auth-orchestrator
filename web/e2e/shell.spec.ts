import { expect, test } from "@playwright/test";

import { ANALYST } from "../playwright.config";

test.beforeEach(async ({ page }) => {
  // These checks are about the frame, not the tour: mark every tour as seen.
  await page.addInitScript(() => {
    for (const screen of ["home", "reviews", "case"]) {
      localStorage.setItem(`aao.tour.v1.analyst.${screen}`, "seen");
    }
  });
});

test("the sidebar follows navigation and the theme choice survives a reload", async ({ page }) => {
  await page.goto(ANALYST);
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", "dark");
  const nav = page.getByRole("navigation", { name: "Navegação" });
  await expect(nav.getByRole("link", { name: "Início" })).toHaveAttribute("aria-current", "page");

  await nav.getByRole("link", { name: "Fila de revisão" }).click();
  await expect(page).toHaveURL(/\/reviews$/);
  await expect(nav.getByRole("link", { name: "Fila de revisão" })).toHaveAttribute("aria-current", "page");
  await expect(nav.getByRole("link", { name: "Início" })).not.toHaveAttribute("aria-current");

  // The cookie is saved by a server action: wait for its POST before reloading.
  const saved = page.waitForResponse((response) => response.request().method() === "POST");
  await page.getByRole("button", { name: "Claro" }).click();
  await expect(html).toHaveAttribute("data-theme", "light");
  await expect(page.getByRole("button", { name: "Claro" })).toHaveAttribute("aria-pressed", "true");
  await saved;
  await page.reload();
  await expect(html).toHaveAttribute("data-theme", "light");
});

test("keyboard users can skip the sidebar", async ({ page }) => {
  await page.goto(ANALYST);
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Pular para o conteúdo" });
  await expect(skip).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#content")).toBeFocused();
});
