import { expect, test } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID, LEGACY_APP_EVENT_ID, OTHER_EVENT_ID, SCENARIO_EVENT_ID } from "../test/fixtures.ts";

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

test("analyst: the demo-panel decisions are filtered by origin, badged DEMO and show the app signals", async ({
  page,
}) => {
  await page.goto(`${ANALYST}/decisions`);
  await page.getByRole("combobox", { name: "Origem" }).selectOption("scenario");
  await page.getByRole("button", { name: "Filtrar" }).click();
  await expect(page).toHaveURL(/origin=scenario/);
  const rows = page.getByRole("table").getByRole("row");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(1).getByText("DEMO · new_wifi")).toBeVisible();

  await page.getByRole("link", { name: "Abrir o trace da decisão 6b7c8d9e" }).click();
  await expect(page).toHaveURL(new RegExp(`/decisions/${SCENARIO_EVENT_ID}$`));
  await expect(page.getByTestId("demo-badge")).toHaveText("DEMO · new_wifi");
  await expect(page.getByRole("note")).toContainText("fora do aprendizado");
  const app = page.getByRole("region", { name: "Sinais do app" });
  await expect(app).toContainText("WIFI_NEW_NETWORK");
  await expect(app).toContainText("Na sombra (rules-v4)");
  await expect(app).not.toContainText("wifi:");
  const sections = app.getByTestId("app-sections");
  await expect(sections.getByRole("heading", { name: "Seções enviadas pelo app" })).toBeVisible();
  await expect(sections).toContainText("Toquenão enviada");
  await expect(sections).toContainText("Permissão de localizaçãoconcedida");
  await expect(sections).toContainText("Tipo de redeWi-Fi");

  // A decision recorded before the sections were audited (5.8b) reads "não registrado".
  await page.goto(`${ANALYST}/decisions/${LEGACY_APP_EVENT_ID}`);
  const older = page.getByRole("region", { name: "Sinais do app" }).getByTestId("app-sections");
  await expect(older).toContainText("Seções enviadas pelo appnão registrado");
  await expect(older).toContainText("anterior ao registro das seções");
});

test("analyst: a demo-panel case is badged DEMO with why, a real one is not", async ({ page }) => {
  await page.goto(`${ANALYST}/reviews/${OTHER_EVENT_ID}`);
  await expect(page.getByTestId("demo-badge")).toHaveText("DEMO · sim_swap");
  await expect(page.getByRole("note")).toContainText("fora do aprendizado");
  await page.goto(`${ANALYST}/reviews/${EVENT_ID}`);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("3f1c2a9e");
  await expect(page.getByTestId("demo-badge")).toHaveCount(0);
});
