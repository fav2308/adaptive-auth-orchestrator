"use server";

import { cookies } from "next/headers";

import { isTheme, THEME_COOKIE } from "./theme";

const ONE_YEAR_S = 60 * 60 * 24 * 365;

/** Save the chosen theme. Anything but a known theme is ignored. */
export async function setTheme(theme: string): Promise<void> {
  if (!isTheme(theme)) return;
  (await cookies()).set(THEME_COOKIE, theme, {
    path: "/",
    maxAge: ONE_YEAR_S,
    sameSite: "lax",
    httpOnly: false,
  });
}
