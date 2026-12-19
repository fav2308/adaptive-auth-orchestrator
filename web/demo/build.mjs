// make demo-gif: record each variant of the walkthrough and turn it into a GIF.
// Default: English and Portuguese, light theme (the two in the README). Other variants:
//   DEMO_VARIANTS="en-US:dark pt-BR:dark" npm run demo-gif
// Run from web/ after `npm run build`. Needs ffmpeg.
import { spawnSync } from "node:child_process";

const variants = (process.env.DEMO_VARIANTS || "en-US:light pt-BR:light").split(/\s+/).filter(Boolean);

/** The README's are light: demo.gif (English) and demo.pt-BR.gif; dark ones say so. */
export function outputOf(locale, theme) {
  const name = locale === "en-US" ? "demo" : `demo.${locale}`;
  return `../docs/assets/${name}${theme === "light" ? "" : `.${theme}`}.gif`;
}

for (const variant of variants) {
  const [locale, theme] = variant.split(":");
  if (!["en-US", "pt-BR"].includes(locale) || !["dark", "light"].includes(theme)) {
    throw new Error(`unknown variant ${variant}: use en-US|pt-BR : dark|light`);
  }
  const env = { ...process.env, DEMO_LOCALE: locale, DEMO_THEME: theme, DEMO_FRAMES: `demo/frames/${locale}-${theme}` };
  const steps = [
    ["npx", ["playwright", "test", "-c", "playwright.demo.config.ts"]],
    ["node", ["demo/make-gif.mjs", env.DEMO_FRAMES, outputOf(locale, theme)]],
  ];
  for (const [command, args] of steps) {
    const run = spawnSync(command, args, { env, stdio: "inherit" });
    if (run.status !== 0) process.exit(run.status ?? 1);
  }
}
