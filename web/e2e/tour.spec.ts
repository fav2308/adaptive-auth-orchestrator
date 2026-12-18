import { expect, test, type Page } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID } from "../test/fixtures.ts";

/** The open tour popover (driver.js). */
const popover = (page: Page) => page.locator(".driver-popover");
const title = (page: Page) => page.locator(".driver-popover-title");

/** driver.js ignores keys while it moves between steps; a person never types that fast. */
const settle = (page: Page) => page.waitForTimeout(250);

/** Walk a tour with the keyboard, checking each title, then finish it. */
async function walk(page: Page, titles: string[], progress: (n: number, total: number) => string) {
  for (const [index, expected] of titles.entries()) {
    await expect(title(page)).toHaveText(expected);
    await expect(page.locator(".driver-popover-progress-text")).toHaveText(
      progress(index + 1, titles.length),
    );
    await settle(page);
    await page.keyboard.press("ArrowRight");
  }
  await expect(popover(page)).toBeHidden();
}

const pt = (n: number, total: number) => `${n} de ${total}`;
const en = (n: number, total: number) => `${n} of ${total}`;

test("analyst: home, queue and case tours open once, replay and can be skipped", async ({ page }) => {
  await page.goto(ANALYST);
  await walk(
    page,
    [
      "Boas-vindas, analista de fraude",
      "Quem você é aqui",
      "Busca e comandos",
      "Idioma",
      "A visão geral da fila",
      "Fila de revisão",
      "Como funciona",
    ],
    pt,
  );

  // Seen: it does not open by itself again, but the button replays it; Esc skips it.
  await page.reload();
  await page.waitForTimeout(1000);
  await expect(popover(page)).toBeHidden();
  await page.getByRole("button", { name: "Abrir o tour guiado desta tela" }).click();
  await expect(title(page)).toHaveText("Boas-vindas, analista de fraude");
  await settle(page);
  await page.keyboard.press("ArrowRight");
  await expect(title(page)).toHaveText("Quem você é aqui");
  await settle(page);
  await page.keyboard.press("ArrowLeft");
  await expect(title(page)).toHaveText("Boas-vindas, analista de fraude");
  await settle(page);
  await page.keyboard.press("Escape");
  await expect(popover(page)).toBeHidden();

  // Each screen has its own tour.
  await page.getByRole("link", { name: "Fila de revisão" }).first().click();
  await walk(page, ["A ordem da fila", "O prazo do Pix retido", "Como funciona"], pt);

  await page.goto(`${ANALYST}/reviews/${EVENT_ID}`);
  await walk(
    page,
    [
      "Prazo deste caso",
      "Os fatos da decisão",
      "Por que o score",
      "O histórico do cliente",
      "O parecer do agente é uma sugestão",
      "O veredito é seu e é final",
    ],
    pt,
  );

  const seen = await page.evaluate(() => Object.keys(localStorage).sort());
  expect(seen).toEqual([
    "aao.tour.v2.analyst.case",
    "aao.tour.v2.analyst.home",
    "aao.tour.v2.analyst.reviews",
  ]);
});

test("finops: home and showback tours in English", async ({ page, context }) => {
  await context.addCookies([{ name: "aao_locale", value: "en-US", url: FINOPS }]);
  await page.goto(FINOPS);
  await walk(
    page,
    [
      "Welcome, FinOps",
      "Who you are here",
      "Search and commands",
      "Language",
      "The month at a glance",
      "Showback",
      "Budgets",
      "LLM cost",
      "How it works",
    ],
    en,
  );

  await page.getByRole("link", { name: "Showback" }).first().click();
  await walk(
    page,
    [
      "The month",
      "Totals",
      "The cost explorer",
      "Who pays each cost",
      "Budgets and alerts",
      "Frozen price",
      "Export CSV",
      "LLM cost",
    ],
    en,
  );

  // The close button skips a replayed tour too.
  await page.getByRole("button", { name: "Open the guided tour of this screen" }).click();
  await page.locator(".driver-popover-close-btn").click();
  await expect(popover(page)).toBeHidden();

  // The glossary is one click away from the help panel.
  await page.getByText("How it works", { exact: true }).click();
  await page.getByRole("link", { name: "See the glossary" }).click();
  await expect(page.getByRole("heading", { name: "Glossary" })).toBeVisible();
  await expect(page.getByText("Attribution to the trigger")).toBeVisible();
});

test("both roles: decisions, trace and policies have their own tours", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("aao.tour.v2.analyst.home", "seen"));
  await page.goto(`${ANALYST}/decisions`);
  await walk(page, ["Filtros", "Toda decisão", "Como funciona"], pt);

  await page.goto(`${ANALYST}/decisions/${EVENT_ID}`);
  await walk(page, ["O resumo da decisão", "Etapa por etapa", "Como funciona"], pt);

  await page.goto(`${ANALYST}/policies`);
  await walk(
    page,
    ["O que a sombra mudaria", "Faixas com o piso", "Regras gerais", "Como funciona"],
    pt,
  );

  await page.goto(`${FINOPS}/policies`);
  await expect(title(page)).toHaveText("O que a sombra mudaria");
});
