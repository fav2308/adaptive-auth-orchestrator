import Link from "next/link";

import type { Messages } from "@/i18n/messages";
import type { TourScreen } from "@/tour/tours";

/** "How it works": the rules behind a screen, in a few lines, and the glossary. */
export function HelpPanel({ screen, t }: { screen: TourScreen; t: Messages }) {
  return (
    <details className="help" data-tour="help">
      <summary>{t.help.title}</summary>
      <ul>
        {t.help.screens[screen].map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <Link href="/glossary">{t.help.glossaryLink}</Link>
    </details>
  );
}
