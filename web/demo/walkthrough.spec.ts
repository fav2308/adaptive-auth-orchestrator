import { mkdirSync, rmSync, writeFileSync } from "node:fs";

import { expect, test, type BrowserContext, type Locator, type Page } from "@playwright/test";

import { ANALYST, FINOPS } from "../playwright.config";
import { EVENT_ID } from "../test/fixtures.ts";
import { FRAMES_DIR } from "./frames";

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

test.beforeAll(() => {
  rmSync(FRAMES_DIR, { recursive: true, force: true });
  mkdirSync(FRAMES_DIR, { recursive: true });
});

test("walkthrough", async ({ browser }) => {
  test.setTimeout(240_000);

  // Fraud analyst.
  {
    const [context, page] = await open(browser, ANALYST);
    const stop = await record(context, page);
    await caption(page, "Fraud analyst: the queue at a glance");
    await pause(page, 900);
    await hover(page, page.getByText("Cases in the queue"), "Two cases waiting. Is any of them close to its deadline?");
    await hover(page, page.getByRole("link", { name: "3f1c2a9e" }).first(), "This one has 24 minutes left: I start here.");

    await caption(page, "Search finds a case, a consumer or a command");
    await click(page, page.getByRole("button", { name: /^Search/ }), "I jump straight to it by its id.");
    await page.getByRole("combobox", { name: "Search and commands" }).pressSequentially(EVENT_ID.slice(0, 6), {
      delay: 140,
    });
    const option = page.getByRole("option", { name: /Case 3f1c2a9e/ });
    await expect(option).toBeVisible();
    await pause(page, 500);
    await click(page, option, "That is the held Pix. Open it.");
    await expect(page).toHaveURL(new RegExp(`/reviews/${EVENT_ID}$`));
    await page.waitForLoadState("networkidle");

    await caption(page, "A held Pix: the deadline, the facts and why the score");
    await hover(page, page.getByText(/^left$/i).first(), "Without my verdict in 24 minutes, the Pix is denied.");
    await hover(page, page.getByText("NEW_DEVICE").first(), "First time on this device: +20 points.");
    await hover(page, page.getByText("HIGH_VALUE_TRANSACTION").first(), "R$1,500 from a new account, on a new device. Suspicious.");

    await caption(page, "The analyst decides; recording always asks to confirm");
    await click(page, page.getByRole("radio", { name: /Fraud/ }), "New device plus a high-value Pix: I call it fraud.");
    await click(page, page.getByRole("button", { name: "Review and record" }), "One last look before it is final.");
    const dialog = page.getByRole("dialog", { name: "Confirm verdict" });
    await expect(dialog).toBeVisible();
    await hover(page, dialog.getByRole("button", { name: "Confirm and record" }), "Final and audited. In real life I would confirm here...");
    await caption(page, "Back: nothing is recorded in this demo");
    await click(page, dialog.getByRole("button", { name: "Back" }), "...but this is a demo, so I back out.");
    await expect(dialog).toBeHidden();

    await click(page, page.getByRole("link", { name: "Decisions", exact: true }), "How did the orchestrator decide this one?");
    await expect(page).toHaveURL(/\/decisions$/);
    await page.waitForLoadState("networkidle");
    await caption(page, "Every decision, filterable, with its time and cost");
    await hover(page, page.getByRole("combobox", { name: /Outcome/i }).first(), "I can filter by outcome, consumer, reason code or score.");
    await click(page, page.locator(`a[href="/decisions/${EVENT_ID}"]`).first(), "Manual review, flagged as degraded. Let me see why.");
    await expect(page).toHaveURL(new RegExp(`/decisions/${EVENT_ID}$`));
    await page.waitForLoadState("networkidle");

    await caption(page, "The trace: each step with its time and cost event");
    await hover(page, page.getByText("timed out").first(), "The bureau timed out at 250 ms: the decision went on degraded.");
    await scroll(page, 420);
    await pause(page, 900);

    await click(page, page.getByRole("link", { name: "Policies", exact: true }), "Which policy sent it to review?");
    await expect(page).toHaveURL(/\/policies$/);
    await page.waitForLoadState("networkidle");
    await caption(page, "Policies, read-only: bands after the security floor, and the shadow");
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
    await caption(page, "FinOps: secured authentications per real, and the month's pace");
    await pause(page, 900);
    await hover(page, page.getByText("Secured authentications per BRL"), "How much security does each real buy us?");
    await hover(page, page.getByText("Month-end projection"), "At this pace we end the month right on budget.");
    await hover(page, page.getByText("Over budget").first(), "Payments is already over budget. Who spent it?");

    await click(page, page.getByRole("link", { name: "Open showback" }), "The showback will tell me.");
    await expect(page).toHaveURL(/\/showback/);
    await page.waitForLoadState("networkidle");
    await caption(page, "Showback: each cost is charged to whoever triggered it");
    await pause(page, 700);
    await scroll(page, 520);
    await caption(page, "Cost explorer: by day and category, forecast per cost center");
    await hover(page, page.locator('[data-tour="explorer"]').getByText("Over budget on").first(), "At this pace, payments breaks its budget on 12/02.");
    await scroll(page, 480);
    await caption(page, "Cost center by category, and each budget with its alerts");
    await hover(page, page.locator('[data-tour="matrix"]').getByText("CC-4120").first(), "Cards: most of it is enrichment. Worth a talk with that team.");
    await pause(page, 1200);
    await stop();
    await context.close();
  }

  writeFileSync(`${FRAMES_DIR}/frames.json`, JSON.stringify(frames));
  expect(frames.length).toBeGreaterThan(100);
});
