import { expect, test } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID, SYNTHETIC_CPF } from "../test/fixtures.ts";

import { shortcutsReady } from "./ready";

test.beforeEach(async ({ page }) => {
  // These checks are about the frame, not the tour: mark every tour as seen.
  await page.addInitScript(() => {
    for (const role of ["analyst", "finops"]) {
      for (const screen of ["home", "reviews", "case", "showback"]) {
        localStorage.setItem(`aao.tour.v2.${role}.${screen}`, "seen");
      }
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

test("analyst: find a case from the palette, choose a verdict by key, never record it", async ({ page }) => {
  await page.goto(ANALYST);
  await shortcutsReady(page);
  await page.keyboard.press("Control+K");
  const search = page.getByRole("combobox", { name: "Busca e comandos" });
  await expect(search).toBeFocused();
  await search.fill(EVENT_ID.slice(0, 6));
  await expect(page.getByRole("option", { name: /Caso 3f1c2a9e/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
  await expect(page.getByRole("heading", { level: 1 })).toContainText("3f1c2a9e");

  await page.keyboard.press("2");
  await expect(page.getByRole("radio", { name: /Fraude/ })).toBeChecked();
  await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));

  await page.keyboard.press("?");
  const help = page.getByRole("dialog", { name: "Atalhos de teclado" });
  await expect(help).toBeVisible();
  await expect(help.getByText(/nunca registra um veredito/)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(help).toBeHidden();

  // The radio has the focus: "g" is not typing, so g then h goes home.
  await page.keyboard.press("g");
  await page.keyboard.press("h");
  await expect(page).toHaveURL(new RegExp(`${ANALYST}/?$`));
});

test("analyst: find a customer's cases by CPF, shown masked, and open the held one", async ({ page }) => {
  await page.goto(ANALYST);
  await shortcutsReady(page);
  await page.keyboard.press("Control+K");
  const search = page.getByRole("combobox", { name: "Busca e comandos" });
  await search.pressSequentially(SYNTHETIC_CPF);
  await expect(search).toHaveValue("100.055.433-39");
  await expect(page.getByText("Casos deste cliente · ***.055.433-**")).toBeVisible();
  await expect(page.getByRole("option", { name: /Decisão 5e6f7a8b/ })).toBeVisible();
  await page.getByRole("option", { name: /Caso 3f1c2a9e · aguardando revisão/ }).click();
  await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
  await expect(page.getByTestId("case-cpf")).toHaveText("***.055.433-**");
  await expect(page.getByText("100.055.433-39")).toHaveCount(0);

  await page.keyboard.press("Control+K");
  await search.pressSequentially("10005543338");
  await expect(page.getByRole("status").filter({ hasText: "Este CPF não é válido" })).toBeVisible();
});

test("finops: the palette finds a cost center and [ goes to the previous month", async ({ page }) => {
  await page.goto(FINOPS);
  await shortcutsReady(page);
  await page.getByRole("button", { name: /Buscar/ }).click();
  await page.getByRole("combobox").fill("CC-41");
  await expect(page.getByRole("option", { name: /CC-4120/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/showback#cc-CC-4120$/);
  await expect(page.locator("#cc-CC-4120")).toBeVisible();
  await page.keyboard.press("[");
  await expect(page).toHaveURL(/\/showback\?period=\d{4}-\d{2}$/);
});
