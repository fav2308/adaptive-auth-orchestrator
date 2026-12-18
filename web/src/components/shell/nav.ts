import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";

import type { IconName } from "../Icon";

export type Screen = "home" | "showback" | "reviews" | "decisions" | "policies" | "glossary";
export type NavGroup = keyof Messages["shell"]["groups"];

export interface NavItem {
  id: Screen;
  href: string;
  icon: IconName;
}

const HOME: NavItem = { id: "home", href: "/", icon: "home" };
const GLOSSARY: NavItem = { id: "glossary", href: "/glossary", icon: "book" };
const DECISIONS: NavItem = { id: "decisions", href: "/decisions", icon: "trace" };
const POLICIES: NavItem = { id: "policies", href: "/policies", icon: "policy" };

/** The screens of each role, grouped as the sidebar shows them (also the palette's "go to"). */
export const NAV: Record<OperatorRole, { group: NavGroup; items: NavItem[] }[]> = {
  analyst: [
    {
      group: "operation",
      items: [HOME, { id: "reviews", href: "/reviews", icon: "queue" }, DECISIONS, POLICIES],
    },
    { group: "help", items: [GLOSSARY] },
  ],
  finops: [
    {
      group: "finops",
      items: [HOME, { id: "showback", href: "/showback", icon: "coins" }, DECISIONS, POLICIES],
    },
    { group: "help", items: [GLOSSARY] },
  ],
};

/** Without a role (the API did not say who the key is) only the glossary is reachable. */
const NO_ROLE: { group: NavGroup; items: NavItem[] }[] = [{ group: "help", items: [GLOSSARY] }];

export function navFor(role: OperatorRole | null): { group: NavGroup; items: NavItem[] }[] {
  return role ? NAV[role] : NO_ROLE;
}
