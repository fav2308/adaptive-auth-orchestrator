import { defineConfig, devices } from "@playwright/test";

/**
 * Browser tests of the dashboard (the guided tours). They run the production build against a
 * mock operator API, one dashboard per role, as in compose. Build first: `npm run build`.
 */
const API = "http://127.0.0.1:3901";
const dashboard = (role: "analyst" | "finops", port: number) => ({
  command: `npx next start --port ${port}`,
  url: `http://127.0.0.1:${port}/api/health`,
  reuseExistingServer: !process.env.CI,
  env: {
    AAO_API_URL: API,
    AAO_OPERATOR_KEY: `e2e-${role}-key`,
    NEXT_TELEMETRY_DISABLED: "1",
  },
});

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  // Reduced motion: the tour skips its animations, so key presses are never mid-transition.
  use: { trace: "off", locale: "pt-BR", timezoneId: "America/Sao_Paulo", reducedMotion: "reduce" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "node e2e/mock-ops-api.ts",
      url: `${API}/health`,
      reuseExistingServer: !process.env.CI,
    },
    dashboard("analyst", 3902),
    dashboard("finops", 3903),
  ],
});

export const ANALYST = "http://127.0.0.1:3902";
export const FINOPS = "http://127.0.0.1:3903";
