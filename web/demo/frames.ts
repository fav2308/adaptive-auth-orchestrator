/** The variant being recorded, set by demo/build.mjs (defaults: English, dark theme). */
export const LOCALE = (process.env.DEMO_LOCALE ?? "en-US") as "en-US" | "pt-BR";
export const THEME = (process.env.DEMO_THEME ?? "dark") as "dark" | "light";
/** Where the walkthrough saves its frames (git-ignored). */
export const FRAMES_DIR = process.env.DEMO_FRAMES ?? `demo/frames/${LOCALE}-${THEME}`;
