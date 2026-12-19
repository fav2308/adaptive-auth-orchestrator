"use server";

import { cookies } from "next/headers";

import { isLocale, LOCALE_COOKIE } from "./messages";

const ONE_YEAR_S = 60 * 60 * 24 * 365;

/** Save the chosen language. Anything but a supported locale is ignored. */
export async function setLocale(locale: string): Promise<void> {
  if (!isLocale(locale)) return;
  (await cookies()).set(LOCALE_COOKIE, locale, {
    path: "/",
    maxAge: ONE_YEAR_S,
    sameSite: "lax",
    httpOnly: false,
  });
}
