import type { Page } from "@playwright/test";

/** Wait until the page listens to shortcuts: a key pressed before hydration is lost. */
export async function shortcutsReady(page: Page): Promise<void> {
  await page.locator('html[data-shortcuts="ready"]').waitFor({ state: "attached" });
}
