import { expect, test } from "@playwright/test";

import { ANALYST } from "../playwright.config";
import { EVENT_ID, OTHER_EVENT_ID } from "../test/fixtures.ts";

import { shortcutsReady } from "./ready";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    for (const screen of ["home", "reviews", "case"]) {
      localStorage.setItem(`aao.tour.v1.analyst.${screen}`, "seen");
    }
  });
});

test("the case desk explains the score and shows the customer's history", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 }); // wide enough for the queue rail
  await page.goto(`${ANALYST}/reviews/${EVENT_ID}`);
  const rail = page.getByRole("navigation", { name: "Casos na fila" });
  await expect(rail.getByRole("link")).toHaveCount(2);
  await expect(rail.getByRole("link").first()).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("timer")).toHaveText(/^2\d:\d\d$/);

  const score = page.getByRole("region", { name: "Por que o score é 35" });
  await expect(score.getByRole("listitem")).toHaveCount(2);
  await expect(score.getByText("+20 pts")).toBeVisible();
  await expect(score.getByRole("heading", { name: "Regras da política" })).toBeVisible();

  const history = page.getByRole("region", { name: "Histórico do cliente" });
  await expect(history.getByRole("row")).toHaveCount(2);
  await expect(history.getByRole("cell", { name: "Fraude" })).toBeVisible();
});

test("a verdict is recorded only after confirming, then the next case opens", async ({ page }) => {
  const posts: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST") posts.push(request.url());
  });
  await page.goto(`${ANALYST}/reviews/${EVENT_ID}`);
  await shortcutsReady(page);
  await page.keyboard.press("1");
  await expect(page.getByRole("radio", { name: /Legítimo/ })).toBeChecked();

  await page.keyboard.press("Control+Enter");
  const dialog = page.getByRole("dialog", { name: "Confirmar veredito" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Registrar Legítimo para o caso 3f1c2a9e?");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  expect(posts).toEqual([]);

  await page.getByRole("button", { name: /Revisar e registrar/ }).click();
  await dialog.getByRole("button", { name: "Confirmar e registrar" }).click();
  await expect(page).toHaveURL(new RegExp(`/reviews/${OTHER_EVENT_ID}\\?recorded=${EVENT_ID}`));
  await expect(page.getByText("Veredito registrado para o evento 3f1c2a9e.")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("8a7b6c5d");
});
