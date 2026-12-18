import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";

import { Icon } from "../Icon";

import { NavLink } from "./NavLink";
import { navFor } from "./nav";

/** The screens of a role; the current one is marked by the link itself. */
export function RoleNav({ role, t }: { role: OperatorRole | null; t: Messages }) {
  return (
    <nav className="nav" aria-label={t.nav.label}>
      {navFor(role).map(({ group, items }) => (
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
