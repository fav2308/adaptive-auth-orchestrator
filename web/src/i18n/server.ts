import "server-only";

import { cookies, headers } from "next/headers";

import { LOCALE_COOKIE, messagesFor, resolveLocale, type Locale, type Messages } from "./messages";

/** The request's language and dictionary (server components only). */
export async function getI18n(): Promise<{ locale: Locale; t: Messages }> {
  const [cookieStore, headerList] = await Promise.all([cookies(), headers()]);
  const locale = resolveLocale(
    cookieStore.get(LOCALE_COOKIE)?.value,
    headerList.get("accept-language"),
  );
  return { locale, t: messagesFor(locale) };
}
