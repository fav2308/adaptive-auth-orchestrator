import { mkdirSync, rmSync } from "node:fs";

import { expect, test, type Locator, type Page } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID } from "../test/fixtures.ts";
import { FRAMES_DIR } from "./frames";

/**
 * One walkthrough of both dashboards, in English, on SYNTHETIC data: a frame per scene, with
 * a caption. `demo/make-gif.mjs` turns the frames into docs/assets/demo.gif.
 */
let frame = 0;
/** How long a scene frame and a "about to click" frame stay on screen, in ms. */
const SCENE_MS = 2600;
const CLICK_MS = 1300;
/** Where the drawn pointer is, per page (screenshots do not show the real mouse). */
const pointers = new WeakMap<Page, { x: number; y: number }>();

/** Draw the overlays (caption, pointer, click ring) in the top layer, above any dialog. */
async function overlay(
  page: Page,
  caption: string,
  pointer: { x: number; y: number } | undefined,
  clicking: boolean,
): Promise<void> {
  await page.evaluate(
    ({ text, at, ring }) => {
      for (const id of ["demo-caption", "demo-ring", "demo-pointer"]) document.getElementById(id)?.remove();
      const layer = (id: string, style: Partial<CSSStyleDeclaration>): HTMLElement => {
        // A popover joins the top layer after any open dialog, so it stays above it.
        const el = document.createElement("div");
        el.id = id;
        el.popover = "manual";
        Object.assign(el.style, { position: "fixed", margin: "0", padding: "0", border: "0" }, style);
        document.body.append(el);
        el.showPopover();
        return el;
      };
      const label = layer("demo-caption", {
        inset: "auto auto 24px 50%",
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
      label.textContent = text;
      if (!at) return;
      if (ring) {
        layer("demo-ring", {
          left: `${at.x - 22}px`,
          top: `${at.y - 22}px`,
          width: "44px",
          height: "44px",
          borderRadius: "50%",
          background: "transparent",
          border: "3px solid #ffc400",
          boxShadow: "0 0 0 6px rgba(255, 196, 0, .18)",
        });
      }
      const arrow = layer("demo-pointer", {
        left: `${at.x - 3}px`,
        top: `${at.y - 2}px`,
        width: "28px",
        height: "40px",
        background: "transparent",
        filter: "drop-shadow(0 2px 3px rgba(0,0,0,.6))",
      });
      arrow.innerHTML =
        '<svg width="28" height="40" viewBox="0 0 14 20" xmlns="http://www.w3.org/2000/svg">' +
        '<path d="M1.5 1.5 L1.5 16 L5 12.6 L7.6 18.4 L10 17.3 L7.5 11.6 L12.3 11.6 Z" ' +
        'fill="#ffffff" stroke="#000000" stroke-width="1.2" stroke-linejoin="round"/></svg>';
    },
    { text: caption, at: pointer, ring: clicking },
  );
}

async function save(page: Page, holdMs: number): Promise<void> {
  frame += 1;
  // The hold time travels in the file name: NN-<ms>.png, read by make-gif.mjs.
  await page.screenshot({ path: `${FRAMES_DIR}/${String(frame).padStart(2, "0")}-${holdMs}.png` });
}

/** Wait for the page to settle, show the caption and the pointer, save a scene frame. */
async function shoot(page: Page, caption: string): Promise<void> {
  await page.waitForLoadState("networkidle");
  await overlay(page, caption, pointers.get(page), false);
  await save(page, SCENE_MS);
}

/** Move the pointer onto the target, save a frame with a click ring, then click it. */
async function clickOn(page: Page, target: Locator, caption: string): Promise<void> {
  await target.scrollIntoViewIfNeeded();
  const box = await target.boundingBox();
  if (!box) throw new Error(`no box for ${caption}`);
  const at = { x: Math.round(box.x + Math.min(box.width / 2, 40)), y: Math.round(box.y + box.height / 2) };
  await page.mouse.move(at.x, at.y, { steps: 6 });
  pointers.set(page, at);
  await overlay(page, caption, at, true);
  await save(page, CLICK_MS);
  await page.evaluate(() => {
    for (const id of ["demo-caption", "demo-ring", "demo-pointer"]) document.getElementById(id)?.remove();
  });
  await target.click();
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
      await clickOn(page, page.getByRole("button", { name: /^Search/ }), "Search (or Ctrl+K)");
      await page.getByRole("combobox", { name: "Search and commands" }).pressSequentially(EVENT_ID.slice(0, 6));
      const option = page.getByRole("option", { name: /Case 3f1c2a9e/ });
      await expect(option).toBeVisible();
      await shoot(page, "Search finds a case, a consumer or a command");
      await clickOn(page, option, "Open the case");
      await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
      await shoot(page, "A held Pix: its deadline, the facts and why the score");
      await clickOn(page, page.getByRole("radio", { name: /Fraud/ }), "The analyst chooses the verdict");
      await clickOn(page, page.getByRole("button", { name: "Review and record" }), "Review and record");
      const dialog = page.getByRole("dialog", { name: "Confirm verdict" });
      await expect(dialog).toBeVisible();
      await shoot(page, "Recording always asks to confirm; the verdict is final");
      await clickOn(page, dialog.getByRole("button", { name: "Back" }), "Back: nothing is recorded in this demo");
      await expect(dialog).toBeHidden();
      await clickOn(page, page.getByRole("link", { name: "Decisions", exact: true }), "Decisions");
      await expect(page).toHaveURL(/\/decisions$/);
      await shoot(page, "Every decision, filterable, with its time and cost");
      await clickOn(page, page.locator(`a[href="/decisions/${EVENT_ID}"]`).first(), "Open a decision");
      await expect(page).toHaveURL(new RegExp(`/decisions/${EVENT_ID}$`));
      await shoot(page, "The trace: each step with its time and cost event");
      await clickOn(page, page.getByRole("link", { name: "Policies", exact: true }), "Policies");
      await expect(page).toHaveURL(/\/policies$/);
      await shoot(page, "Policies, read-only: bands after the security floor, and the shadow");
    } else {
      await shoot(page, "FinOps: secured authentications per real, and the month's pace");
      await clickOn(page, page.getByRole("link", { name: "Open showback" }), "Open showback");
      await expect(page).toHaveURL(/\/showback/);
      await page.waitForLoadState("networkidle");
      await page.locator('[data-tour="explorer"]').scrollIntoViewIfNeeded();
      await shoot(page, "Cost explorer: by day and category, forecast per cost center");
      await page.locator('[data-tour="matrix"]').scrollIntoViewIfNeeded();
      await shoot(page, "Showback: each cost is charged to whoever triggered it");
    }
    await context.close();
  }
});
