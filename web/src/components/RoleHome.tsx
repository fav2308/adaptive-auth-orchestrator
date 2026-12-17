import Link from "next/link";

import { format, type Messages } from "@/i18n/messages";
import type { OperatorView } from "@/lib/ops";

interface Card {
  id: string;
  title: string;
  body: string;
  /** The screen; none yet: shown as coming soon. */
  href?: string;
}

function cardsFor(operator: OperatorView, t: Messages): Card[] {
  if (operator.role === "analyst") {
    return [
      { id: "queue", ...t.home.analyst.queue },
      { id: "decide", ...t.home.analyst.decide },
    ];
  }
  return [
    { id: "showback", ...t.home.finops.showback, href: "/showback" },
    { id: "budgets", ...t.home.finops.budgets, href: "/showback#budgets" },
    { id: "llm", ...t.home.finops.llm, href: "/showback#llm" },
  ];
}

/** The landing page of a role: who is signed in and what this role can do. */
export function RoleHome({ operator, t }: { operator: OperatorView; t: Messages }) {
  return (
    <>
      <section className="identity" data-tour="identity">
        <span className="badge">{t.operator.role[operator.role]}</span>
        <span>{format(t.operator.signedAs, { operator: operator.operator_id })}</span>
      </section>
      <h1>{t.home.heading}</h1>
      <ul className="cards">
        {cardsFor(operator, t).map((card) => (
          <li key={card.id} className="card" data-tour={`card-${card.id}`}>
            <h2>{card.title}</h2>
            <p>{card.body}</p>
            {card.href ? (
              <Link className="button" href={card.href}>
                {t.home.open}
              </Link>
            ) : (
              <span className="card__soon">{t.home.soon}</span>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
