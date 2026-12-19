import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { Sidebar } from "@/components/shell/Sidebar";
import { getI18n } from "@/i18n/server";
import { attempt } from "@/lib/ops";
import { currentOperator } from "@/lib/session";
import { CommandCenter } from "@/shortcuts/CommandCenter";
import { getTheme } from "@/theme/server";

import "./globals.css";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getI18n();
  return { title: `${t.app.subtitle} · ${t.app.title}`, robots: { index: false, follow: false } };
}

export default async function RootLayout({ children }: { children: ReactNode }) {
  const [{ locale, t }, theme, operator] = await Promise.all([
    getI18n(),
    getTheme(),
    attempt(currentOperator()),
  ]);
  return (
    <html lang={locale} data-theme={theme}>
      <body>
        <a className="skip-link" href="#content">
          {t.shell.skip}
        </a>
        <div className="shell">
          <Sidebar
            operator={operator.ok ? operator.value : null}
            locale={locale}
            theme={theme}
            t={t}
          />
          <main id="content" className="content" tabIndex={-1}>
            {children}
          </main>
        </div>
        <CommandCenter
          role={operator.ok ? operator.value.role : null}
          locale={locale}
          labels={{
            nav: t.nav,
            palette: t.palette,
            outcome: t.case.outcome,
            shortcuts: t.shortcuts,
            switchTo: t.language.switchTo,
          }}
        />
      </body>
    </html>
  );
}
