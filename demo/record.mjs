// make demo-video: record the Orla demo videos (app + operator dashboard), headless, on a real
// local stack with SYNTHETIC data only. Two variants, each in pt-BR and en-US:
//   - new_wifi: the R$ 1.500,00 Pix asks for a WhatsApp code; the trace shows the app signals.
//     docs/assets/orla-demo[.pt-BR].mp4 and a GIF of each (the README's).
//   - sim_swap: the carrier reports a SIM swapped 1 day ago, so the same Pix asks for a face
//     check (SMS and WhatsApp ruled out); the trace shows the SIM check and the factor.
//     docs/assets/orla-demo-simswap[.pt-BR].mp4, no GIF.
//
//   1. exports the Orla app for web (a recording target, not a product; mobile/README);
//   2. checks that no orchestrator/operator key is in the app export or the dashboard's
//      browser files;
//   3. starts the stack on 127.0.0.1: the orchestrator in memory mode with policy-v5
//      (demo/orch_v5.py, AAO_DEMO_SCENARIOS and AAO_SHADOW_SCORING on), the bank
//      (BANK_DEMO=true), the app export with the bank behind it on one origin
//      (demo/serve-app.mjs), the dashboard's production build (operator key server-side only)
//      and the stage page (demo/stage.html);
//   4. per variant and language, on a fresh orchestrator and bank, plays the script on the
//      stage and saves Chromium's screencast (every repaint, timestamped) with the cuts of the
//      waits;
//   5. encodes the MP4 (H.264, 30 fps) and, for new_wifi, a GIF with ffmpeg.
//
// Needs: Node 22, ffmpeg, web/ built (`npm run build`), mobile/ installed, Playwright's
// Chromium, and a Python with the orchestrator and the bank installed (DEMO_PYTHON, default
// `python`). Every port in 8910-8950 on 127.0.0.1 must be free: it aborts otherwise, and when a
// service it started exits early.
// Env: DEMO_VIDEOS="new_wifi,sim_swap" (default both), DEMO_LOCALES="pt-BR en-US" (default
// both), DEMO_PYTHON, DEMO_SKIP_EXPORT=1, DEMO_ASSETS (output folder, default docs/assets).
import { spawn, spawnSync } from "node:child_process";
import {
  createReadStream,
  existsSync,
  mkdirSync,
  openSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:http";
import { connect, createServer as createTcpServer } from "node:net";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { CAPTIONS } from "./captions.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = join(ROOT, "demo/.out");
const ASSETS = resolve(process.env.DEMO_ASSETS || join(ROOT, "docs/assets"));
const PY = process.env.DEMO_PYTHON || "python";
const LOCALES = (process.env.DEMO_LOCALES || "pt-BR en-US")
  .split(/\s+/)
  .filter(Boolean);
/** The two videos: which demo scenario the panel turns on, the file name, and a GIF or not. */
const VARIANTS = {
  new_wifi: { scenario: "new_wifi", name: "orla-demo", gif: true },
  sim_swap: { scenario: "sim_swap", name: "orla-demo-simswap", gif: false },
};
const VARIANT_IDS = (process.env.DEMO_VIDEOS || "new_wifi,sim_swap")
  .split(/[\s,]+/)
  .filter(Boolean);
const HOST = "127.0.0.1";
const PORT = { orch: 8910, bank: 8920, app: 8930, dash: 8940, stage: 8950 };
const URL_OF = Object.fromEntries(
  Object.entries(PORT).map(([k, p]) => [k, `http://${HOST}:${p}`]),
);
/** The public SYNTHETIC analyst key of memory mode (demo_profiles.py). Server-side only. */
const OPERATOR_KEY =
  process.env.DEMO_OPERATOR_KEY ??
  ["aaop", "demoanalyst", "demo-analyst-synthetic-not-secret-000"].join("_");
const FPS = 30;
/** The recording is played a little faster than it was driven. */
const SPEED = Number(process.env.DEMO_SPEED ?? 1.15);
const { chromium } = createRequire(join(ROOT, "web/package.json"))(
  "playwright",
);

const run = (cmd, args, opts = {}) => {
  const r = spawnSync(cmd, args, { stdio: "inherit", ...opts });
  if (r.status !== 0)
    throw new Error(`${cmd} ${args.join(" ")} failed (${r.status})`);
};

// ---------------------------------------------------------------- processes (stopped by pid)
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
/** Grace before a process group that ignores SIGTERM gets SIGKILL. */
const STOP_GRACE_MS = 4000;
const children = new Set();
function start(name, cmd, args, { cwd = ROOT, env = {} } = {}) {
  mkdirSync(join(OUT, "logs"), { recursive: true });
  const log = openSync(join(OUT, "logs", `${name}.log`), "w");
  const child = spawn(cmd, args, {
    cwd,
    env: { ...process.env, ...env },
    stdio: ["ignore", log, log],
    detached: true,
  });
  child.label = name;
  child.stopping = false;
  children.add(child);
  child.on("exit", (code, signal) => {
    // Kept in `children` until its whole group is gone (stop): `next start` can exit and
    // leave next-server behind.
    if (child.stopping) return;
    // A service that dies mid-recording would leave a stranger (or nothing) on its port.
    console.error(
      `${name} exited early (${signal ?? code}); see demo/.out/logs/${name}.log`,
    );
    process.exit(1);
  });
  return child;
}
/** Is any process of the child's group (its own, detached) still alive? */
function groupAlive(child) {
  try {
    process.kill(-child.pid, 0);
    return true;
  } catch {
    return false;
  }
}
function signalGroup(child, signal) {
  try {
    process.kill(-child.pid, signal);
  } catch {
    try {
      child.kill(signal);
    } catch {
      /* already gone */
    }
  }
}
/** SIGTERM to the child's process group (next start forks next-server), SIGKILL after the grace. */
async function stop(child) {
  if (!child) return;
  child.stopping = true;
  if (!groupAlive(child)) return void children.delete(child);
  signalGroup(child, "SIGTERM");
  const deadline = Date.now() + STOP_GRACE_MS;
  while (groupAlive(child) && Date.now() < deadline) await sleep(100);
  if (groupAlive(child)) {
    console.warn(`${child.label} did not stop on SIGTERM: SIGKILL`);
    signalGroup(child, "SIGKILL");
  }
  children.delete(child);
}
const stopAll = () => Promise.all([...children].map(stop));
// Until every group it started is gone, `children` keeps it, so an exit in the middle of a stop
// (an error, a second signal) still reaches stopAllNow.
/** On process exit nothing async runs: SIGTERM, a short synchronous wait, then SIGKILL. */
function stopAllNow() {
  const left = [...children].filter(groupAlive);
  left.forEach((c) => {
    c.stopping = true;
    signalGroup(c, "SIGTERM");
  });
  const wait = new Int32Array(new SharedArrayBuffer(4));
  const deadline = Date.now() + STOP_GRACE_MS;
  while (left.some(groupAlive) && Date.now() < deadline)
    Atomics.wait(wait, 0, 0, 100);
  left.filter(groupAlive).forEach((c) => signalGroup(c, "SIGKILL"));
}
process.on("exit", stopAllNow);
for (const [sig, code] of [
  ["SIGHUP", 129],
  ["SIGINT", 130],
  ["SIGTERM", 143],
]) {
  process.on(sig, () => {
    void stopAll().finally(() => process.exit(code));
  });
}

/** Free when nobody listens on it and it can be bound on HOST. */
async function portFree(port) {
  const listening = await new Promise((ok) => {
    const socket = connect({ host: HOST, port });
    socket.setTimeout(500);
    socket.once("connect", () => (socket.destroy(), ok(true)));
    socket.once("timeout", () => (socket.destroy(), ok(false)));
    socket.once("error", () => ok(false));
  });
  if (listening) return false;
  return new Promise((ok) => {
    const probe = createTcpServer();
    probe.once("error", () => ok(false));
    probe.listen(port, HOST, () => probe.close(() => ok(true)));
  });
}
async function needFree(port, what) {
  if (!(await portFree(port)))
    throw new Error(
      `port ${port} (${what}) is already in use on ${HOST}: stop what listens there first`,
    );
}

/** Up when the URL answers ok and the child that serves it is still ours and running. */
async function healthy(url, what, child, tries = 120) {
  for (let i = 0; i < tries; i++) {
    if (child && child.exitCode !== null)
      throw new Error(
        `${what} exited (${child.exitCode}); see demo/.out/logs/`,
      );
    try {
      if ((await fetch(url)).ok) return;
    } catch {
      /* not up yet */
    }
    await sleep(250);
  }
  throw new Error(`${what} did not start (${url}); see demo/.out/logs/`);
}

const PYTHONPATH = [
  join(ROOT, "demo"),
  join(ROOT, "src"),
  join(ROOT, "bank/src"),
  process.env.PYTHONPATH,
]
  .filter(Boolean)
  .join(":");

async function startBackend() {
  await needFree(PORT.orch, "orchestrator");
  await needFree(PORT.bank, "bank");
  const orch = start(
    "orchestrator",
    PY,
    ["-m", "uvicorn", "orch_v5:app", "--host", HOST, "--port", `${PORT.orch}`],
    {
      env: {
        PYTHONPATH,
        AAO_STORAGE_BACKEND: "memory",
        AAO_IDEMPOTENCY_BACKEND: "memory",
        AAO_DEMO_SCENARIOS: "true",
        AAO_SHADOW_SCORING: "true",
      },
    },
  );
  await healthy(`${URL_OF.orch}/health`, "orchestrator", orch);
  const bank = start(
    "bank",
    PY,
    [
      "-m",
      "uvicorn",
      "--factory",
      "bank_sim.main:create_app",
      "--host",
      HOST,
      "--port",
      `${PORT.bank}`,
    ],
    { env: { PYTHONPATH, BANK_DEMO: "true", BANK_AAO_BASE_URL: URL_OF.orch } },
  );
  await healthy(`${URL_OF.bank}/v1/demo`, "bank", bank);
  return [orch, bank];
}

function stageServer() {
  const fonts = join(ROOT, "mobile/node_modules/@expo-google-fonts/inter");
  const files = {
    "/stage.html": [join(ROOT, "demo/stage.html"), "text/html; charset=utf-8"],
    "/fonts/500.ttf": [
      join(fonts, "500Medium/Inter_500Medium.ttf"),
      "font/ttf",
    ],
    "/fonts/600.ttf": [
      join(fonts, "600SemiBold/Inter_600SemiBold.ttf"),
      "font/ttf",
    ],
    "/fonts/700.ttf": [join(fonts, "700Bold/Inter_700Bold.ttf"), "font/ttf"],
  };
  const server = createServer((req, res) => {
    const hit = files[new URL(req.url ?? "/", "http://x").pathname];
    if (!hit) return void res.writeHead(404).end();
    res.writeHead(200, { "content-type": hit[1] });
    createReadStream(hit[0]).pipe(res);
  });
  return new Promise((ok, fail) => {
    server.once("error", fail);
    server.listen(PORT.stage, HOST, () => ok(server));
  });
}

// ---------------------------------------------------------------- the script
const appText = (locale) => {
  const pt = createRequire(import.meta.url)("../mobile/src/i18n/pt-BR.json");
  const lang = createRequire(import.meta.url)(
    `../mobile/src/i18n/${locale}.json`,
  );
  /** The app's label in the recorded language, found by its pt-BR text. */
  return (text) => {
    const key = Object.keys(pt).find((k) => pt[k] === text);
    if (!key) throw new Error(`no app text ${text}`);
    return lang[key];
  };
};

async function record(browser, variant, locale) {
  const C = CAPTIONS[variant.id][locale];
  const A = appText(locale);
  const L = (await import(`../web/src/i18n/${locale}.ts`))[
    locale === "pt-BR" ? "ptBR" : "enUS"
  ];
  const framesDir = join(OUT, `frames-${variant.id}-${locale}`);
  rmSync(framesDir, { recursive: true, force: true });
  mkdirSync(framesDir, { recursive: true });

  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    locale,
    timezoneId: "America/Sao_Paulo",
    colorScheme: "light",
    reducedMotion: "no-preference",
  });
  await context.addCookies([
    { name: "aao_locale", value: locale, url: URL_OF.dash },
    { name: "aao_theme", value: "light", url: URL_OF.dash },
  ]);
  // The dashboard's guided tours are shown elsewhere; here every screen opens without one.
  await context.addInitScript(() => {
    for (const screen of [
      "home",
      "reviews",
      "case",
      "showback",
      "decisions",
      "trace",
      "policies",
    ]) {
      for (const r of ["analyst", "finops"])
        localStorage.setItem(`aao.tour.v2.${r}.${screen}`, "seen");
    }
  });
  const page = await context.newPage();
  page.setDefaultTimeout(20_000);
  const app = page.frameLocator("#app");
  const dash = page.frameLocator("#dash");
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));

  const frames = [];
  const cuts = [];
  const now = () => Date.now() / 1000;
  await page.goto(
    `${URL_OF.stage}/stage.html?app=${encodeURIComponent(`${URL_OF.app}/`)}&dash=${encodeURIComponent(`${URL_OF.dash}/`)}`,
  );
  await page.evaluate((c) => window.stage.setup(c), C);
  const cdp = await context.newCDPSession(page);
  cdp.on("Page.screencastFrame", (event) => {
    const file = `${String(frames.length + 1).padStart(5, "0")}.jpg`;
    writeFileSync(join(framesDir, file), Buffer.from(event.data, "base64"));
    frames.push({ file, at: event.metadata.timestamp ?? now() });
    void cdp
      .send("Page.screencastFrameAck", { sessionId: event.sessionId })
      .catch(() => undefined);
  });
  await cdp.send("Page.startScreencast", {
    format: "jpeg",
    quality: 90,
    maxWidth: 1920,
    maxHeight: 1080,
  });

  const pause = (ms) => page.waitForTimeout(ms);
  const caption = async (text, hold = 0) => {
    await page.evaluate((t) => window.stage.caption(t), text);
    if (hold) await pause(hold);
  };
  const focus = (side) => page.evaluate((s) => window.stage.focus(s), side);
  let pointer = { x: 1100, y: 600 };
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
  async function glide(to) {
    const from = pointer;
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const distance = Math.hypot(dx, dy);
    if (distance < 2) return;
    const bend = Math.min(60, distance * 0.15);
    const ctl = {
      x: from.x + dx / 2 - (dy / distance) * bend,
      y: from.y + dy / 2 + (dx / distance) * bend,
    };
    const steps = Math.round(Math.min(16, Math.max(5, distance / 45)));
    for (let i = 1; i <= steps; i++) {
      const t = ease(i / steps);
      const x = (1 - t) ** 2 * from.x + 2 * (1 - t) * t * ctl.x + t * t * to.x;
      const y = (1 - t) ** 2 * from.y + 2 * (1 - t) * t * ctl.y + t * t * to.y;
      await page.mouse.move(x, y);
      await page.evaluate(([px, py]) => window.stage.pointer(px, py), [x, y]);
    }
    pointer = to;
  }
  /** The visible area of each pane on the stage (the phone's screen, the dashboard's page). */
  const PANES = {
    app: { x0: 115, x1: 505, y0: 86, y1: 930 },
    dash: { x0: 600, x1: 1882, y0: 108, y1: 908 },
  };
  async function aim(target) {
    await target.waitFor({ state: "visible" });
    let box = await target.boundingBox();
    if (!box) throw new Error("target has no box");
    const pane = box.x < 560 ? PANES.app : PANES.dash;
    if (box.y < pane.y0 + 20 || box.y + box.height > pane.y1 - 30) {
      // Out of view: bring it in with the wheel, as a person would, not by a jump.
      await glide({
        x: Math.round((pane.x0 + pane.x1) / 2),
        y: Math.round((pane.y0 + pane.y1) / 2),
      });
      await wheel(Math.round(box.y - (pane.y0 + pane.y1) / 2));
      box = await target.boundingBox();
      if (!box || box.y < pane.y0 || box.y + box.height > pane.y1) {
        await target.scrollIntoViewIfNeeded();
        box = await target.boundingBox();
      }
      if (!box) throw new Error("target has no box");
    }
    return {
      x: Math.round(box.x + Math.min(box.width / 2, 40)),
      y: Math.round(box.y + box.height / 2),
    };
  }
  async function click(target, after = 380) {
    const at = await aim(target);
    await glide(at);
    await pause(60);
    await page.evaluate(([x, y]) => window.stage.ripple(x, y), [at.x, at.y]);
    await page.mouse.down();
    await pause(70);
    await page.mouse.up();
    await pause(after);
  }
  const hover = async (target, dwell = 900) => {
    await glide(await aim(target));
    await pause(dwell);
  };
  /** To the right of the words; `top` puts the tip at their top edge, so the arrow hangs
   * into the gap below instead of over the next line. */
  const beside = async (target, dwell, { top = false } = {}) => {
    await aim(target);
    const box = await target.boundingBox();
    await glide({
      x: Math.round(box.x + box.width + 14),
      y: Math.round(top ? box.y + 2 : box.y + box.height / 2),
    });
    await pause(dwell);
  };
  const tap = (text, after) =>
    click(app.getByText(A(text), { exact: true }).last(), after);
  const pad = async (digits) => {
    for (const d of digits)
      await click(app.getByRole("button", { name: d, exact: true }), 60);
  };
  const appSees = (text, timeout) =>
    app
      .getByText(text, { exact: false })
      .locator("visible=true")
      .first()
      .waitFor({ state: "visible", timeout });
  /** Waits nobody wants to watch are cut out of the video (the screen does not change). */
  const cutWhile = async (wait) => {
    const from = now();
    await wait();
    cuts.push([from, now() - 0.25]);
  };
  async function wheel(pixels) {
    const notch = pixels > 0 ? 60 : -60;
    for (let done = 0; Math.abs(done) < Math.abs(pixels); done += notch) {
      await page.mouse.wheel(0, notch);
      await pause(16);
    }
    await pause(350);
  }
  const typeKey = async (key) => {
    const field = app
      .getByLabel(A("Chave Pix: CPF, celular, e-mail ou chave aleatória"))
      .first();
    await click(field, 150);
    await field.pressSequentially(key, { delay: 18 });
    await pause(150);
  };
  async function pix(key, cents) {
    await typeKey(key);
    await tap("Continuar", 150);
    await tap("Sim, continuar", 150);
    await pad(cents);
    await pause(150);
    await tap("Continuar", 250);
    await click(app.getByText(A("Enviar Pix"), { exact: true }).last(), 200);
  }

  try {
    await play();
  } catch (error) {
    await page
      .screenshot({ path: join(OUT, `failed-${variant.id}-${locale}.png`) })
      .catch(() => undefined);
    throw error;
  }
  async function traceAppSignals(row) {
    await click(row.getByRole("link").first(), 300);
    await cutWhile(() =>
      dash.getByText(L.trace.app.title, { exact: true }).waitFor(),
    );
    await pause(900);
    await glide({ x: 1240, y: 600 });
    const heading = dash.getByText(L.trace.app.title, { exact: true });
    const top = (await heading.boundingBox())?.y ?? 700;
    await wheel(top - 150);
    // The caption waits for the screen it describes.
    await caption(C.trace);
    await pause(600);
    // Beside the words, so the pointer never hides what it points at.
    await beside(
      dash.getByText(L.trace.app.sections.title, { exact: true }),
      1500,
    );
    await beside(
      dash.getByText(L.trace.app.sections.absent, { exact: true }).first(),
      3000,
    );
  }
  async function traceSimSwap(row) {
    await click(row.getByRole("link").first(), 300);
    const simStep = dash
      .getByText(L.trace.rules.sim_check, { exact: true })
      .first();
    await cutWhile(() => simStep.waitFor());
    await pause(900);
    await glide({ x: 1240, y: 600 });
    // The SIM check and the factor picked, both in view (the Rules and factor stage).
    const top = (await simStep.boundingBox())?.y ?? 700;
    await wheel(top - 380);
    await caption(C.sim);
    await pause(600);
    // The pointer stays clear of what it points at: right of the excluded factors, then right
    // of the reason code (the factor picked, face_biometrics, is in plain view above it).
    await beside(
      dash.getByText('["otp_sms","otp_whatsapp"]', { exact: true }).first(),
      3600,
      { top: true },
    );
    await caption(C.factor);
    await beside(
      dash.getByText("SIM_CHANGED_RECENTLY", { exact: true }).first(),
      3800,
      { top: true },
    );
  }
  async function play() {
    // Title card, while the app and dashboard load behind it (cut down to a few seconds).
    await pause(600);
    const titleFrom = now();
    await page.evaluate(() => window.stage.load());
    await app
      .getByText(A("Li e aceito os Termos e o Aviso de privacidade"))
      .waitFor();
    await app
      .getByText(A("Li e aceito os Termos e o Aviso de privacidade"))
      .click();
    await app.getByText(A("Continuar"), { exact: true }).last().click();
    await app.getByText(A("Já tenho conta"), { exact: true }).waitFor();
    await dash
      .getByRole("link", { name: L.nav.decisions, exact: true })
      .waitFor();
    await pause(1500);
    cuts.push([titleFrom + 3.4, now() - 0.1]);
    await page.evaluate(() => window.stage.card("title", false));
    await focus("app");
    await pause(700);

    // Login: picker, password, binding with a face check, then the two signal explainers.
    await caption(C.login);
    await tap("Já tenho conta", 300);
    await click(app.getByText("Lúcia", { exact: true }), 400);
    await pad("2468");
    await caption(C.bind);
    await cutWhile(() =>
      app.getByText(A("Continuar"), { exact: true }).last().waitFor(),
    );
    await pause(1200);
    await tap("Continuar", 300);
    await cutWhile(() => appSees("capture-demo-ok"));
    await pause(700);
    await click(
      app.getByText("capture-demo-ok", { exact: false }).first(),
      250,
    );
    await click(app.getByText(A("Tirar foto"), { exact: false }).first(), 200);
    await cutWhile(() => appSees(A("Ir para o início")));
    await pause(900);
    const explainers = now();
    await tap("Ir para o início", 500);
    await tap("Agora não", 500);
    await tap("Continuar", 300);
    await appSees(A("Fazer um Pix"));
    cuts.push([explainers + 0.2, now() - 0.1]);
    await caption(C.home, 2200);

    // Pix 1: R$ 50,00, the routine confirmation (the account password).
    await caption(C.pix1);
    await tap("Fazer um Pix", 300);
    await pix("feira.da.orla@exemplo.test", "5000");
    await cutWhile(() => appSees(A("Por que estou vendo isso?")));
    await caption(C.routine, 1500);
    await pad("2468");
    await cutWhile(() => appSees(A("Fazer outro Pix")));
    await pause(1300);

    // The demo panel: the variant's scenario on, the DEMO strip.
    await caption(C.panel);
    await tap("Voltar ao início", 400);
    await tap("Você", 500);
    const version = app.getByText(
      A("Versão {version}").replace("{version}", "0.1.0"),
      { exact: true },
    );
    await glide(await aim(version));
    for (let i = 0; i < 7; i++) {
      await page.evaluate(
        ([x, y]) => window.stage.ripple(x, y),
        [pointer.x, pointer.y],
      );
      await page.mouse.down();
      await page.mouse.up();
      await pause(110);
    }
    await appSees(variant.scenario);
    await pause(500);
    await click(app.getByText(variant.scenario, { exact: true }), 900);
    await caption(C.banner, 1800);
    await click(app.getByText("✕", { exact: true }).first(), 500);
    await pause(900);

    // Pix 2: R$ 1.500,00. new_wifi: a WhatsApp code. sim_swap: OTP ruled out, a face check.
    await caption(C.pix2);
    await tap("Pix", 400);
    await tap("Enviar", 300);
    await pix("atelie.sol@exemplo.test", "150000");
    if (variant.id === "sim_swap") {
      await cutWhile(() => appSees("capture-demo-ok"));
      // The face screen and its why sentence ("a recent change to the line") stay readable.
      await caption(C.face, 2600);
      await click(
        app.getByText("capture-demo-ok", { exact: false }).first(),
        300,
      );
      await click(
        app.getByText(A("Tirar foto"), { exact: false }).first(),
        200,
      );
    } else {
      await cutWhile(() => appSees("123456"));
      await caption(C.otp, 1800);
      const otp = app.getByLabel(A("Código de 6 dígitos")).first();
      await click(otp, 150);
      await otp.pressSequentially("123456", { delay: 140 });
    }
    await cutWhile(() => appSees(A("Fazer outro Pix")));
    await pause(1300);

    // Pix 3: R$ 2.000,00, held for review.
    await caption(C.pix3);
    await tap("Fazer outro Pix", 300);
    await pix("atelie.sol@exemplo.test", "200000");
    await cutWhile(() => appSees(A("Seu Pix está em análise")));
    await glide({ x: 548, y: 640 });
    await caption(C.held, 3800);

    // The dashboard: decisions by origin, the DEMO badge, then the R$ 1.500,00 trace (new_wifi:
    // the app signals; sim_swap: the SIM check and the factor picked).
    await focus("dash");
    await caption(C.decisions);
    await click(
      dash.getByRole("link", { name: L.nav.decisions, exact: true }),
      300,
    );
    await cutWhile(() =>
      dash.getByRole("button", { name: L.decisions.filters.apply }).waitFor(),
    );
    const origin = dash
      .getByRole("combobox", {
        name: new RegExp(L.decisions.filters.origin, "i"),
      })
      .first();
    await click(origin, 200);
    await origin.selectOption("scenario");
    await pause(500);
    await click(
      dash.getByRole("button", { name: L.decisions.filters.apply }),
      300,
    );
    await cutWhile(() =>
      dash.getByText(L.decisions.filters.clear).first().waitFor(),
    );
    await pause(1500);
    await caption(C.badge);
    await hover(dash.getByText(`DEMO · ${variant.scenario}`).first(), 2600);
    const row = dash
      .getByRole("row")
      .filter({ hasText: /1\.500,00|1,500\.00/ });
    if (variant.id === "sim_swap") await traceSimSwap(row);
    else await traceAppSignals(row);

    // The review queue: the held Pix is legitimate.
    await click(
      dash.getByRole("link", { name: L.nav.reviews, exact: true }),
      300,
    );
    const caseLink = dash.locator('a[href^="/reviews/"]').first();
    await cutWhile(() => caseLink.waitFor());
    await caption(C.review);
    await pause(600);
    await click(caseLink, 300);
    const legit = dash.getByRole("radio", {
      name: new RegExp(L.verdict.options.legitimate),
    });
    await cutWhile(() => legit.waitFor({ state: "attached" }));
    await pause(700);
    await glide({ x: 1240, y: 600 });
    const verdictTop = (await legit.boundingBox())?.y ?? 700;
    await wheel(verdictTop - 420);
    await click(legit, 400);
    await click(dash.getByRole("button", { name: L.verdict.review }), 400);
    const dialog = dash.getByRole("dialog", { name: L.verdict.confirm.title });
    await dialog.waitFor();
    await pause(900);
    await click(
      dialog.getByRole("button", { name: L.verdict.confirm.submit }),
      900,
    );
    await pause(800);

    // Back in the app: released (the app polls; the wait is cut).
    await focus("app");
    await glide({ x: 310, y: 640 });
    await cutWhile(() => appSees(A("Liberado depois da análise."), 120_000));
    await caption(C.released);
    await pause(3200);

    // End card.
    await caption("");
    await page.evaluate(() => window.stage.card("end", true));
    await pause(4200);
  }
  // The screen does not repaint while it stays still: the last frame holds until the end.
  const endAt = now();
  await cdp.send("Page.stopScreencast");
  if (frames.length) frames.push({ file: frames.at(-1).file, at: endAt });
  await context.close();
  if (errors.length)
    console.warn(`page errors (${locale}):\n${errors.join("\n")}`);
  writeFileSync(
    join(framesDir, "frames.json"),
    JSON.stringify({ frames, cuts }, null, 1),
  );
  return { framesDir, frames, cuts };
}

// ---------------------------------------------------------------- compose with ffmpeg
/** Frames on the video's clock: the cut stretches are removed, the screen they ended on kept. */
export function timeline(frames, cuts) {
  const sorted = [...cuts]
    .sort((a, b) => a[0] - b[0])
    .filter(([a, b]) => b > a);
  const removedBefore = (t) =>
    sorted.reduce((sum, [a, b]) => sum + Math.max(0, Math.min(t, b) - a), 0);
  const inCut = (t) => sorted.some(([a, b]) => t > a && t < b);
  const out = [];
  let last = null;
  for (const cut of sorted) {
    // The latest frame before a cut's end is what the screen showed when it ended.
    cut.lastInside = [...frames].reverse().find((f) => f.at <= cut[1]) ?? null;
  }
  const events = [
    ...frames.map((f) => ({ t: f.at, f })),
    ...sorted.map((c) => ({ t: c[1], f: c.lastInside })),
  ].sort((x, y) => x.t - y.t);
  for (const { t, f } of events) {
    if (!f || inCut(t)) continue;
    const at = t - removedBefore(t);
    if (last && Math.abs(at - last.at) < 1e-4) out.pop();
    last = { file: f.file, at };
    out.push(last);
  }
  const t0 = out[0]?.at ?? 0;
  return out.map((f) => ({ ...f, at: f.at - t0 }));
}

function compose(variant, locale, { framesDir, frames, cuts }) {
  const list = timeline(frames, cuts);
  const lines = ["ffconcat version 1.0"];
  list.forEach((f, i) => {
    const next = list[i + 1];
    lines.push(
      `file '${join(framesDir, f.file)}'`,
      `duration ${(next ? Math.max(0.001, next.at - f.at) : 0.5).toFixed(4)}`,
    );
  });
  lines.push(`file '${join(framesDir, list.at(-1).file)}'`);
  const concat = join(framesDir, "list.ffconcat");
  writeFileSync(concat, `${lines.join("\n")}\n`);
  const name = locale === "en-US" ? variant.name : `${variant.name}.${locale}`;
  const mp4 = join(ASSETS, `${name}.mp4`);
  const gif = join(ASSETS, `${name}.gif`);
  run("ffmpeg", [
    "-y",
    "-loglevel",
    "error",
    "-f",
    "concat",
    "-safe",
    "0",
    "-i",
    concat,
    "-vf",
    `setpts=PTS/${SPEED},fps=${FPS},format=yuv420p`,
    "-c:v",
    "libx264",
    "-preset",
    "slow",
    "-crf",
    "24",
    "-tune",
    "stillimage",
    "-movflags",
    "+faststart",
    "-an",
    mp4,
  ]);
  const probe = spawnSync("ffprobe", [
    "-v",
    "error",
    "-show_entries",
    "format=duration",
    "-of",
    "csv=p=0",
    mp4,
  ]);
  const mb = (f) => (statSync(f).size / 1024 / 1024).toFixed(1);
  const made = `${variant.id} ${locale}: ${mp4} ${Number(probe.stdout).toFixed(1)} s ${mb(mp4)} MB`;
  if (!variant.gif) return void console.log(made);
  // The README GIF: the same cut, faster and smaller (a palette from the whole clip).
  const gifFilter =
    "setpts=PTS/1.3,fps=8,scale=960:-1:flags=lanczos,split[a][b];" +
    "[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle";
  run("ffmpeg", [
    "-y",
    "-loglevel",
    "error",
    "-i",
    mp4,
    "-vf",
    gifFilter,
    "-loop",
    "0",
    gif,
  ]);
  console.log(`${made}; ${gif} ${mb(gif)} MB`);
}

// ---------------------------------------------------------------- main
async function main() {
  if (spawnSync("ffmpeg", ["-version"]).status !== 0)
    throw new Error("ffmpeg is needed");
  if (!existsSync(join(ROOT, "web/.next/BUILD_ID")))
    throw new Error("build the dashboard first: cd web && npm run build");
  const variants = VARIANT_IDS.map((id) => {
    if (!VARIANTS[id]) throw new Error(`no demo variant ${id}`);
    for (const locale of LOCALES)
      if (!CAPTIONS[id]?.[locale])
        throw new Error(`no captions for ${id} ${locale}`);
    return { id, ...VARIANTS[id] };
  });
  for (const [what, port] of Object.entries(PORT)) await needFree(port, what);
  mkdirSync(OUT, { recursive: true });
  mkdirSync(ASSETS, { recursive: true });
  const appDir = join(OUT, "app");
  if (!process.env.DEMO_SKIP_EXPORT || !existsSync(appDir)) {
    rmSync(appDir, { recursive: true, force: true });
    run(
      "npx",
      ["expo", "export", "--platform", "web", "--output-dir", appDir],
      {
        cwd: join(ROOT, "mobile"),
        env: {
          ...process.env,
          EXPO_OFFLINE: "1",
          EXPO_PUBLIC_BANK_URL: URL_OF.app,
          EXPO_PUBLIC_DASHBOARD_URL: URL_OF.dash,
        },
      },
    );
  }
  // ADR-0052 §1 / ADR-0038: no key in the app, none in the dashboard's browser files.
  run("node", [
    join(ROOT, "mobile/scripts/no-keys.js"),
    appDir,
    join(ROOT, "web/.next/static"),
  ]);

  const appServer = start("app", "node", [
    join(ROOT, "demo/serve-app.mjs"),
    appDir,
    `${PORT.app}`,
    URL_OF.bank,
  ]);
  const dashboard = start(
    "dashboard",
    "node",
    [
      "node_modules/next/dist/bin/next",
      "start",
      "--port",
      `${PORT.dash}`,
      "-H",
      HOST,
    ],
    {
      cwd: join(ROOT, "web"),
      env: {
        AAO_API_URL: URL_OF.orch,
        AAO_OPERATOR_KEY: OPERATOR_KEY,
        NEXT_TELEMETRY_DISABLED: "1",
      },
    },
  );
  const stage = await stageServer();
  // The signals are ours (stop the services, then exit): Playwright's own SIGINT handler would
  // exit before the services are stopped. The browser is closed on exit either way.
  const browser = await chromium.launch({
    handleSIGINT: false,
    handleSIGTERM: false,
    handleSIGHUP: false,
  });
  try {
    await healthy(`${URL_OF.app}/`, "app", appServer);
    await healthy(`${URL_OF.dash}/api/health`, "dashboard", dashboard);
    for (const variant of variants) {
      for (const locale of LOCALES) {
        const backend = await startBackend();
        try {
          compose(variant, locale, await record(browser, variant, locale));
        } finally {
          await Promise.all(backend.map(stop));
        }
      }
    }
  } finally {
    await browser.close();
    stage.close();
    await Promise.all([stop(dashboard), stop(appServer)]);
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(error);
    process.exit(1);
  });
}
