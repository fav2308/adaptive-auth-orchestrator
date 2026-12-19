import Link from "next/link";

import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";

export type Screen = "home" | "showback" | "reviews";

const SCREENS: Record<OperatorRole, { id: Screen; href: string }[]> = {
  finops: [
    { id: "home", href: "/" },
    { id: "showback", href: "/showback" },
  ],
  analyst: [
    { id: "home", href: "/" },
    { id: "reviews", href: "/reviews" },
  ],
};

/** The screens of a role; the current one is marked for assistive technology. */
export function RoleNav({ role, current, t }: { role: OperatorRole; current: Screen; t: Messages }) {
  return (
    <nav className="nav" aria-label={t.nav.label}>
      {SCREENS[role].map((screen) => (
        <Link
          key={screen.id}
          href={screen.href}
          className="nav__link"
          aria-current={screen.id === current ? "page" : undefined}
        >
          {t.nav[screen.id]}
        </Link>
      ))}
    </nav>
  );
}
