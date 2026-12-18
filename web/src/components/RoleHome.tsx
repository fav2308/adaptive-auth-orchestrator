import Link from "next/link";
import type { ReactNode } from "react";

import { format, type Messages } from "@/i18n/messages";
import type { OperatorView } from "@/lib/ops";

import { Icon, type IconName } from "./Icon";

interface Card {
  id: string;
  title: string;
  body: string;
  icon: IconName;
  /** The screen that does it. */
  href: string;
}

function cardsFor(operator: OperatorView, t: Messages): Card[] {
  if (operator.role === "analyst") {
    return [
      { id: "queue", ...t.home.analyst.queue, icon: "queue", href: "/reviews" },
      { id: "decide", ...t.home.analyst.decide, icon: "shield", href: "/reviews" },
    ];
  }
  return [
    { id: "showback", ...t.home.finops.showback, icon: "coins", href: "/showback" },
    { id: "budgets", ...t.home.finops.budgets, icon: "clock", href: "/showback#budgets" },
    { id: "llm", ...t.home.finops.llm, icon: "spark", href: "/showback#llm" },
  ];
}

/** The landing page of a role: who is signed in, its overview, and what this role can do. */
export function RoleHome({
  operator,
  t,
  children,
}: {
  operator: OperatorView;
  t: Messages;
  /** The role's overview (ADR-0046), between the heading and the shortcuts. */
  children?: ReactNode;
}) {
  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow">{t.operator.role[operator.role]}</p>
          <h1>{t.dashboard.heading}</h1>
          <p className="muted">{format(t.operator.signedAs, { operator: operator.operator_id })}</p>
        </div>
      </header>
      {children}
      <h2 className="section-title">{t.home.heading}</h2>
      <ul className="tiles">
        {cardsFor(operator, t).map((card) => (
          <li key={card.id} className="tile" data-tour={`card-${card.id}`}>
            <span className="tile__icon" aria-hidden="true">
              <Icon name={card.icon} size={18} />
            </span>
            <h3>{card.title}</h3>
            <p>{card.body}</p>
            <Link className="button button--ghost" href={card.href}>
              {t.home.open}
              <Icon name="arrowRight" size={14} />
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
