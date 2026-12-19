import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";

import { Icon, type IconName } from "../Icon";

import { NavLink } from "./NavLink";

type Screen = "home" | "showback" | "reviews" | "glossary";
type Group = keyof Messages["shell"]["groups"];

interface Item {
  id: Screen;
  href: string;
  icon: IconName;
}

const HOME: Item = { id: "home", href: "/", icon: "home" };
const GLOSSARY: Item = { id: "glossary", href: "/glossary", icon: "book" };

/** The screens of each role, grouped as the sidebar shows them. */
export const NAV: Record<OperatorRole, { group: Group; items: Item[] }[]> = {
  analyst: [
    { group: "operation", items: [HOME, { id: "reviews", href: "/reviews", icon: "queue" }] },
    { group: "help", items: [GLOSSARY] },
  ],
  finops: [
    { group: "finops", items: [HOME, { id: "showback", href: "/showback", icon: "coins" }] },
    { group: "help", items: [GLOSSARY] },
  ],
};

/** Without a role (the API did not say who the key is) only the glossary is reachable. */
const NO_ROLE: { group: Group; items: Item[] }[] = [{ group: "help", items: [GLOSSARY] }];

/** The screens of a role; the current one is marked by the link itself. */
export function RoleNav({ role, t }: { role: OperatorRole | null; t: Messages }) {
  return (
    <nav className="nav" aria-label={t.nav.label}>
      {(role ? NAV[role] : NO_ROLE).map(({ group, items }) => (
        <div className="nav__group" key={group}>
          <p className="nav__heading">{t.shell.groups[group]}</p>
          <ul>
            {items.map((item) => (
              <li key={item.id}>
                <NavLink href={item.href}>
                  <Icon name={item.icon} />
                  <span>{t.nav[item.id]}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
