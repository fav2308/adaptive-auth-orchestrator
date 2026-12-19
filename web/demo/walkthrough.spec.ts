import { mkdirSync, rmSync, writeFileSync } from "node:fs";

import { expect, test, type BrowserContext, type Locator, type Page } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID, SYNTHETIC_CPF, SYNTHETIC_CPF_MASKED } from "../test/fixtures.ts";
import { enUS } from "../src/i18n/en-US";
import { ptBR } from "../src/i18n/pt-BR";
import { FRAMES_DIR, LOCALE, THEME } from "./frames";
import { SCRIPTS } from "./script";

/** The dashboard's own labels in the recorded language, so locators follow the language. */
const L = LOCALE === "pt-BR" ? ptBR : enUS;
const { captions: C, thoughts: T } = SCRIPTS[LOCALE];
/** A whole-text match, any case (CSS may upper-case a label). Labels here have no regex characters. */
const exact = (text: string): RegExp => new RegExp(`^${text}$`, "i");

/**
 * A screen recording of both dashboards, in English, on SYNTHETIC data, played like a person
 * would: the pointer glides along a curve, text is typed key by key, pages scroll smoothly and
 * each click ripples. Chromium's screencast saves every repaint with its timestamp in
 * demo/frames/; `demo/make-gif.mjs` turns them into docs/assets/demo.gif.
 */

type Point = { x: number; y: number };

/** Timestamped frames from the screencast; written as NNNNN.jpg plus frames.json. */
const frames: { file: string; at: number }[] = [];
const pointers = new WeakMap<Page, Point>();

/** Headless screenshots have no mouse: draw one, and a ripple on each click, in the top layer. */
function installPointer(): void {
  const ensure = (): HTMLElement | null => {
    if (!document.body) return null;
    let arrow = document.getElementById("demo-pointer");
    if (!arrow) {
      arrow = document.createElement("div");
      arrow.id = "demo-pointer";
      arrow.popover = "manual";
      const saved = JSON.parse(sessionStorage.getItem("demo-pointer") ?? '{"x":640,"y":400}') as {
        x: number;
        y: number;
      };
      Object.assign(arrow.style, {
        position: "fixed",
        inset: "0 auto auto 0",
        margin: "0",
        padding: "0",
        border: "0",
        background: "transparent",
        overflow: "visible",
        width: "26px",
        height: "38px",
        pointerEvents: "none",
        transform: `translate(${saved.x - 3}px, ${saved.y - 2}px)`,
        filter: "drop-shadow(0 2px 3px rgba(0,0,0,.55))",
      });
      arrow.innerHTML =
        '<svg width="26" height="38" viewBox="0 0 14 20" xmlns="http://www.w3.org/2000/svg">' +
        '<path d="M1.5 1.5 L1.5 16 L5 12.6 L7.6 18.4 L10 17.3 L7.5 11.6 L12.3 11.6 Z" ' +
        'fill="#ffffff" stroke="#000000" stroke-width="1.1" stroke-linejoin="round"/></svg>';
      document.body.append(arrow);
      arrow.showPopover();
    }
    // A modal dialog opened later sits above the caption and pointer: lift them back on top.
    if (document.querySelector("dialog[open]") && !arrow.dataset.raised) {
      const label = document.getElementById("demo-caption");
      label?.hidePopover();
      label?.showPopover();
      arrow.hidePopover();
      arrow.showPopover();
      arrow.dataset.raised = "1";
    }
    if (!document.querySelector("dialog[open]")) delete arrow.dataset.raised;
    return arrow;
  };
  addEventListener(
    "mousemove",
    (event) => {
      const arrow = ensure();
      if (!arrow) return;
      arrow.style.transform = `translate(${event.clientX - 3}px, ${event.clientY - 2}px)`;
      sessionStorage.setItem("demo-pointer", JSON.stringify({ x: event.clientX, y: event.clientY }));
    },
    true,
  );
  addEventListener(
    "mousedown",
    (event) => {
      if (!ensure()) return;
      const ripple = document.createElement("div");
      ripple.popover = "manual";
      Object.assign(ripple.style, {
        position: "fixed",
        inset: "0 auto auto 0",
        margin: "0",
        padding: "0",
        width: "44px",
        height: "44px",
        borderRadius: "50%",
        background: "rgba(255, 196, 0, .25)",
        border: "3px solid #ffc400",
        pointerEvents: "none",
        transform: `translate(${event.clientX - 22}px, ${event.clientY - 22}px)`,
      });
      document.body.append(ripple);
      ripple.showPopover();
      document.getElementById("demo-pointer")?.hidePopover();
      document.getElementById("demo-pointer")?.showPopover();
      ripple
        .animate(
          [
            { scale: "0.3", opacity: 1 },
            { scale: "1.5", opacity: 0 },
          ],
          { duration: 550, easing: "ease-out" },
        )
        .finished.then(() => ripple.remove());
    },
    true,
  );
  addEventListener("load", () => ensure());
  new MutationObserver(() => ensure()).observe(document, { subtree: true, attributes: true, attributeFilter: ["open"] });
}

/** Show a caption as a lower third, fading in; it replaces the previous one. */
async function caption(page: Page, text: string): Promise<void> {
  await page.evaluate((value) => {
    document.getElementById("demo-caption")?.remove();
    const el = document.createElement("div");
    el.id = "demo-caption";
    el.popover = "manual";
    el.textContent = value;
    Object.assign(el.style, {
      position: "fixed",
      inset: "auto auto 22px 50%",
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
      pointerEvents: "none",
    });
    document.body.append(el);
    el.showPopover();
    el.animate([{ opacity: 0, translate: "0 8px" }, { opacity: 1, translate: "0 0" }], {
      duration: 300,
      easing: "ease-out",
    });
    const pointer = document.getElementById("demo-pointer");
    pointer?.hidePopover();
    pointer?.showPopover();
  }, text);
}

const pause = (page: Page, ms: number): Promise<void> => page.waitForTimeout(ms);

const ease = (t: number): number => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

/** Glide the pointer to a point along a gentle curve, faster in the middle, like a hand. */
async function glide(page: Page, to: Point): Promise<void> {
  const from = pointers.get(page) ?? { x: 640, y: 400 };
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const distance = Math.hypot(dx, dy);
  if (distance < 2) return;
  // The control point bends the path slightly to one side of the straight line.
  const bend = Math.min(80, distance * 0.18);
  const control = { x: from.x + dx / 2 - (dy / distance) * bend, y: from.y + dy / 2 + (dx / distance) * bend };
  const steps = Math.round(Math.min(60, Math.max(20, distance / 14)));
  for (let i = 1; i <= steps; i++) {
    const t = ease(i / steps);
    const x = (1 - t) ** 2 * from.x + 2 * (1 - t) * t * control.x + t * t * to.x;
    const y = (1 - t) ** 2 * from.y + 2 * (1 - t) * t * control.y + t * t * to.y;
    await page.mouse.move(x, y);
    await pause(page, 14);
  }
  pointers.set(page, to);
}

/** Where a person would aim on an element: near the start of its label, not the dead centre.
 * An element out of view is brought in with the wheel first, never by a jump. */
async function aim(page: Page, target: Locator): Promise<Point> {
  await target.waitFor({ state: "visible" });
  let box = await target.boundingBox();
  if (!box) throw new Error("target has no box");
  const view = page.viewportSize() ?? { width: 1280, height: 800 };
  if (box.y < 70 || box.y + box.height > view.height - 90) {
    await scroll(page, Math.round(box.y - view.height / 3));
    box = await target.boundingBox();
    if (!box) throw new Error("target has no box");
  }
  return { x: Math.round(box.x + Math.min(box.width / 2, 36)), y: Math.round(box.y + box.height / 2) };
}

/**
 * Show what the operator is thinking, in a bubble beside the pointer, long enough to read.
 * It flips to the left or above when the pointer is near an edge.
 */
async function think(page: Page, thought: string): Promise<void> {
  const at = pointers.get(page) ?? { x: 640, y: 400 };
  await page.evaluate(
    ({ text, x, y }) => {
      document.getElementById("demo-thought")?.remove();
      const bubble = document.createElement("div");
      bubble.id = "demo-thought";
      bubble.popover = "manual";
      bubble.textContent = text;
      Object.assign(bubble.style, {
        position: "fixed",
        inset: "0 auto auto 0",
        margin: "0",
        maxWidth: "300px",
        padding: "9px 13px",
        borderRadius: "12px",
        background: "#f8fafc",
        color: "#0b1220",
        border: "2px solid #ffc400",
        font: "500 15px/1.4 Inter, system-ui, sans-serif",
        boxShadow: "0 8px 28px rgba(0,0,0,.5)",
        pointerEvents: "none",
        visibility: "hidden",
      });
      document.body.append(bubble);
      bubble.showPopover();
      const { width, height } = bubble.getBoundingClientRect();
      const left = x + 26 + width > innerWidth - 12 ? x - 14 - width : x + 26;
      const top = y + 30 + height > innerHeight - 70 ? y - 12 - height : y + 30;
      bubble.style.transform = `translate(${Math.max(12, left)}px, ${Math.max(12, top)}px)`;
      bubble.style.visibility = "visible";
      bubble.animate([{ opacity: 0, scale: "0.92" }, { opacity: 1, scale: "1" }], { duration: 220, easing: "ease-out" });
      const pointer = document.getElementById("demo-pointer");
      pointer?.hidePopover();
      pointer?.showPopover();
    },
    { text: thought, ...at },
  );
  // About the time it takes to read it, and never less than a beat.
  await pause(page, Math.max(1300, 700 + thought.length * 38));
}

async function unthink(page: Page): Promise<void> {
  await page.evaluate(() => {
    const bubble = document.getElementById("demo-thought");
    if (!bubble) return;
    bubble.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160 }).finished.then(() => bubble.remove());
  });
}

async function hover(page: Page, target: Locator, thought?: string, dwell = 700): Promise<void> {
  await unthink(page);
  await glide(page, await aim(page, target));
  if (thought) await think(page, thought);
  else await pause(page, dwell);
}

async function click(page: Page, target: Locator, thought?: string): Promise<void> {
  await unthink(page);
  await glide(page, await aim(page, target));
  if (thought) await think(page, thought);
  await pause(page, 260);
  await unthink(page);
  await page.mouse.down();
  await pause(page, 90);
  await page.mouse.up();
  await pause(page, 350);
}

/** Scroll with the wheel in small notches, as a trackpad does. */
async function scroll(page: Page, pixels: number): Promise<void> {
  await unthink(page);
  const notch = pixels > 0 ? 40 : -40;
  for (let done = 0; Math.abs(done) < Math.abs(pixels); done += notch) {
    await page.mouse.wheel(0, notch);
    await pause(page, 22);
  }
  await pause(page, 300);
}

/** Record the page: Chromium pushes a frame on every repaint, each with its timestamp. */
async function record(context: BrowserContext, page: Page): Promise<() => Promise<void>> {
  const cdp = await context.newCDPSession(page);
  cdp.on("Page.screencastFrame", (event) => {
    const file = `${String(frames.length + 1).padStart(5, "0")}.jpg`;
    writeFileSync(`${FRAMES_DIR}/${file}`, Buffer.from(event.data, "base64"));
    frames.push({ file, at: event.metadata.timestamp ?? Date.now() / 1000 });
    void cdp.send("Page.screencastFrameAck", { sessionId: event.sessionId }).catch(() => undefined);
  });
  await cdp.send("Page.startScreencast", { format: "jpeg", quality: 92, maxWidth: 1280, maxHeight: 800 });
  return async () => {
    await cdp.send("Page.stopScreencast");
    await cdp.detach();
  };
}

async function open(browser: import("@playwright/test").Browser, base: string): Promise<[BrowserContext, Page]> {
  const context = await browser.newContext({ locale: LOCALE });
  await context.addCookies([
    { name: "aao_locale", value: LOCALE, url: base },
    { name: "aao_theme", value: THEME, url: base },
  ]);
  // The guided tours are shown elsewhere; here every screen opens without one.
  await context.addInitScript(() => {
    for (const screen of ["home", "reviews", "case", "showback", "decisions", "trace", "policies"]) {
      for (const r of ["analyst", "finops"]) localStorage.setItem(`aao.tour.v2.${r}.${screen}`, "seen");
    }
  });
  await context.addInitScript(installPointer);
  const page = await context.newPage();
  page.setDefaultTimeout(10_000);
  await page.goto(base);
  await page.locator('html[data-shortcuts="ready"]').waitFor({ state: "attached" });
  await page.waitForLoadState("networkidle");
  await page.mouse.move(640, 400);
  pointers.set(page, { x: 640, y: 400 });
  return [context, page];
}

/** A label as a literal pattern (it may hold "·" and "*"). */
function escape(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

test.beforeAll(() => {
  rmSync(FRAMES_DIR, { recursive: true, force: true });
  mkdirSync(FRAMES_DIR, { recursive: true });
});

test("walkthrough", async ({ browser }) => {
  test.setTimeout(240_000);
  const pendingHit = L.palette.pendingHit.replace("{event}", EVENT_ID.slice(0, 8));
  const customerOf = L.palette.customerOf.replace("{cpf}", SYNTHETIC_CPF_MASKED);

  // Fraud analyst.
  {
    const [context, page] = await open(browser, ANALYST);
    const stop = await record(context, page);
    await caption(page, C.home);
    await pause(page, 900);
    await hover(page, page.getByText(L.dashboard.analyst.queue.pending, { exact: true }), T.queue);
    await hover(page, page.getByRole("link", { name: EVENT_ID.slice(0, 8) }).first(), T.nextCase);

    await caption(page, C.search);
    await click(page, page.getByRole("button", { name: new RegExp(`^${L.palette.open}`) }), T.search);
    // A SYNTHETIC CPF, masked as it is typed; the palette lists the customer's decisions.
    await page.getByRole("combobox", { name: L.palette.title }).pressSequentially(SYNTHETIC_CPF, { delay: 140 });
    const option = page.getByRole("option", { name: new RegExp(escape(pendingHit)) });
    await expect(option).toBeVisible();
    await pause(page, 400);
    await hover(page, page.getByText(customerOf, { exact: true }), T.customer);
    await click(page, option, T.option);
    await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
    await page.waitForLoadState("networkidle");

    await caption(page, C.case);
    await hover(page, page.getByTestId("case-cpf"), T.cpf);
    await hover(page, page.getByText(exact(L.case.sla.left)).first(), T.deadline);
    await hover(page, page.getByText("NEW_DEVICE").first(), T.newDevice);
    await hover(page, page.getByText("HIGH_VALUE_TRANSACTION").first(), T.highValue);

    await caption(page, C.verdict);
    await click(page, page.getByRole("radio", { name: new RegExp(L.verdict.options.fraud) }), T.fraud);
    await click(page, page.getByRole("button", { name: L.verdict.review }), T.review);
    const dialog = page.getByRole("dialog", { name: L.verdict.confirm.title });
    await expect(dialog).toBeVisible();
    await hover(page, dialog.getByRole("button", { name: L.verdict.confirm.submit }), T.confirm);
    await caption(page, C.back);
    await click(page, dialog.getByRole("button", { name: L.verdict.confirm.cancel }), T.back);
    await expect(dialog).toBeHidden();

    await click(page, page.getByRole("link", { name: L.nav.decisions, exact: true }), T.decisions);
    await expect(page).toHaveURL(/\/decisions$/);
    await page.waitForLoadState("networkidle");
    await caption(page, C.decisions);
    await hover(page, page.getByRole("combobox", { name: new RegExp(L.decisions.filters.outcome, "i") }).first(), T.filters);
    await click(page, page.locator(`a[href="/decisions/${EVENT_ID}"]`).first(), T.openDecision);
    await expect(page).toHaveURL(new RegExp(`/decisions/${EVENT_ID}$`));
    await page.waitForLoadState("networkidle");

    await caption(page, C.trace);
    await hover(page, page.getByText(L.trace.status.timeout).first(), T.timeout);
    await scroll(page, 420);
    await pause(page, 900);

    await click(page, page.getByRole("link", { name: L.nav.policies, exact: true }), T.policies);
    await expect(page).toHaveURL(/\/policies$/);
    await page.waitForLoadState("networkidle");
    await caption(page, C.policies);
    await pause(page, 900);
    await scroll(page, 360);
    await pause(page, 1200);
    await stop();
    await context.close();
  }

  // FinOps.
  {
    const [context, page] = await open(browser, FINOPS);
    const stop = await record(context, page);
    await caption(page, C.finops);
    await pause(page, 900);
    await hover(page, page.getByText(L.dashboard.finops.northStar.title, { exact: true }), T.northStar);
    await hover(page, page.getByText(L.dashboard.finops.projected), T.projection);
    await hover(page, page.getByText(L.showback.budget.status.over, { exact: true }).first(), T.overBudget);

    await click(page, page.getByRole("link", { name: L.dashboard.finops.centers.open }), T.openShowback);
    await expect(page).toHaveURL(/\/showback/);
    await page.waitForLoadState("networkidle");
    await caption(page, C.showback);
    await pause(page, 700);
    await scroll(page, 520);
    await caption(page, C.explorer);
    const reached = (L.costs.forecast.status.reached.split("{day}")[0] ?? "").trim();
    await hover(page, page.locator('[data-tour="explorer"]').getByText(reached).first(), T.forecast);
    await scroll(page, 480);
    await caption(page, C.matrix);
    await hover(page, page.locator('[data-tour="matrix"]').getByText("CC-4120").first(), T.matrix);
    await pause(page, 1200);
    await stop();
    await context.close();
  }

  writeFileSync(`${FRAMES_DIR}/frames.json`, JSON.stringify(frames));
  expect(frames.length).toBeGreaterThan(100);
});
