import type { Metadata } from "next";
import type { ReactNode } from "react";

import { LanguageSwitch } from "@/components/LanguageSwitch";
import { getI18n } from "@/i18n/server";

import "./globals.css";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getI18n();
  return { title: `${t.app.subtitle} · ${t.app.title}`, robots: { index: false, follow: false } };
}

export default async function RootLayout({ children }: { children: ReactNode }) {
  const { locale, t } = await getI18n();
  return (
    <html lang={locale}>
      <body>
        <header className="topbar">
          <div>
            <p className="topbar__title">{t.app.title}</p>
            <p className="topbar__subtitle">{t.app.subtitle}</p>
          </div>
          <LanguageSwitch locale={locale} label={t.language.label} switchTo={t.language.switchTo} />
        </header>
        <main className="content">{children}</main>
        <footer className="footer">{t.app.syntheticNotice}</footer>
      </body>
    </html>
  );
}
