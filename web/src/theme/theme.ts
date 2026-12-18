/** The colour themes of the dashboard (ADR-0042). `system` follows the operating system. */
export const THEMES = ["dark", "light", "system"] as const;
export type Theme = (typeof THEMES)[number];
/** An operations console is read for hours, often next to other dark tools: dark by default. */
export const DEFAULT_THEME: Theme = "dark";
/** Cookie that keeps the chosen theme (not personal data; one year). */
export const THEME_COOKIE = "aao_theme";

export function isTheme(value: unknown): value is Theme {
  return typeof value === "string" && (THEMES as readonly string[]).includes(value);
}

/** The saved theme, or the default when there is none or it is not one we know. */
export function resolveTheme(saved: string | undefined): Theme {
  return isTheme(saved) ? saved : DEFAULT_THEME;
}

/** Show a theme on the page at once (the cookie makes the next server render agree). */
export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}
