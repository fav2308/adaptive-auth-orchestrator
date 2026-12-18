import { defineConfig } from "@playwright/test";

import base from "./playwright.config";

/**
 * The demo GIF (`make demo-gif`): the same servers as the browser tests (production build,
 * mock operator API with SYNTHETIC data), one walkthrough that saves a frame per scene.
 */
export default defineConfig({
  ...base,
  testDir: "demo",
  retries: 0,
  reporter: "list",
  timeout: 120_000,
  use: {
    ...base.use,
    locale: "en-US",
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
