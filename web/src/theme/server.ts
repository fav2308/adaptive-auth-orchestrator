import "server-only";

import { cookies } from "next/headers";

import { resolveTheme, THEME_COOKIE, type Theme } from "./theme";

/** The request's theme (server components only). */
export async function getTheme(): Promise<Theme> {
  return resolveTheme((await cookies()).get(THEME_COOKIE)?.value);
}
