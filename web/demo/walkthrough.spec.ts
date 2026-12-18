import { mkdirSync, rmSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID } from "../test/fixtures.ts";
import { FRAMES_DIR } from "./frames";

/**
 * One walkthrough of both dashboards, in English, on SYNTHETIC data: a frame per scene, with
 * a caption. `demo/make-gif.mjs` turns the frames into docs/assets/demo.gif.
 */
let frame = 0;

/** Wait for the page to settle, show the caption, save the frame. */
async function shoot(page: Page, caption: string): Promise<void> {
  await page.waitForLoadState("networkidle");
  await page.evaluate((text) => {
    document.getElementById("demo-caption")?.remove();
    // A popover joins the top layer after any open dialog, so the caption stays above it.
    const el = document.createElement("div");
    el.id = "demo-caption";
    el.popover = "manual";
    el.textContent = text;
    Object.assign(el.style, {
      position: "fixed",
      inset: "auto auto 24px 50%",
      margin: "0",
      transform: "translateX(-50%)",
      maxWidth: "80%",
      padding: "10px 18px",
      borderRadius: "999px",
      background: "#0b1220",
      color: "#ffffff",
      font: "600 17px/1.35 Inter, system-ui, sans-serif",
      boxShadow: "0 6px 24px rgba(0,0,0,.45)",
      border: "1px solid #338ced",
      textAlign: "center",
    });
    document.body.append(el);
    el.showPopover();
  }, caption);
  frame += 1;
  await page.screenshot({ path: `${FRAMES_DIR}/${String(frame).padStart(2, "0")}.png` });
}

test.beforeAll(() => {
  rmSync(FRAMES_DIR, { recursive: true, force: true });
  mkdirSync(FRAMES_DIR, { recursive: true });
});

test("walkthrough", async ({ browser }) => {
  for (const [role, base] of [
    ["analyst", ANALYST],
    ["finops", FINOPS],
  ] as const) {
    const context = await browser.newContext();
    await context.addCookies([
      { name: "aao_locale", value: "en-US", url: base },
      { name: "aao_theme", value: "dark", url: base },
    ]);
    // The guided tours are shown elsewhere; here every screen opens without one.
    await context.addInitScript(() => {
      for (const screen of ["home", "reviews", "case", "showback", "decisions", "trace", "policies"]) {
        for (const r of ["analyst", "finops"]) localStorage.setItem(`aao.tour.v2.${r}.${screen}`, "seen");
      }
    });
    const page = await context.newPage();
    await page.goto(base);
    await page.locator('html[data-shortcuts="ready"]').waitFor({ state: "attached" });

    if (role === "analyst") {
      await shoot(page, "Fraud analyst: the queue at a glance, from the audit trail");
      await page.keyboard.press("Control+K");
      await page.getByRole("combobox", { name: "Search and commands" }).fill(EVENT_ID.slice(0, 6));
      await expect(page.getByRole("option", { name: /Case 3f1c2a9e/ })).toBeVisible();
      await shoot(page, "Ctrl+K finds a case, a consumer or a command");
      await page.keyboard.press("Enter");
      await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
      await shoot(page, "A held Pix: its deadline, the facts and why the score");
      await page.getByRole("radio", { name: /Fraud/ }).check();
      await page.getByRole("button", { name: "Review and record" }).click();
      await expect(page.getByRole("dialog", { name: "Confirm verdict" })).toBeVisible();
      await shoot(page, "The analyst decides; recording always asks to confirm");
      await page.keyboard.press("Escape");
      await page.goto(`${base}/decisions`);
      await shoot(page, "Every decision, filterable, with its time and cost");
      await page.goto(`${base}/decisions/${EVENT_ID}`);
      await shoot(page, "The trace: each step with its time and cost event");
      await page.goto(`${base}/policies`);
      await shoot(page, "Policies, read-only: bands after the security floor, and the shadow");
    } else {
      await shoot(page, "FinOps: secured authentications per real, and the month's pace");
      await page.goto(`${base}/showback`);
      await page.locator('[data-tour="explorer"]').scrollIntoViewIfNeeded();
      await shoot(page, "Cost explorer: by day and category, forecast per cost center");
      await page.locator('[data-tour="matrix"]').scrollIntoViewIfNeeded();
      await shoot(page, "Showback: each cost is charged to whoever triggered it");
    }
    await context.close();
  }
});
