import Link from "next/link";

import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";
import { GuidedTour } from "@/tour/GuidedTour";
import { tourSteps, tourStorageKey, type TourScreen } from "@/tour/tours";

export type Screen = "home" | "showback" | "reviews" | "glossary";

const SCREENS: Record<OperatorRole, { id: Screen; href: string }[]> = {
  finops: [
    { id: "home", href: "/" },
    { id: "showback", href: "/showback" },
    { id: "glossary", href: "/glossary" },
  ],
  analyst: [
    { id: "home", href: "/" },
    { id: "reviews", href: "/reviews" },
    { id: "glossary", href: "/glossary" },
  ],
};

interface Props {
  role: OperatorRole;
  current: Screen;
  /** The guided tour to offer on this page, if it has one. */
  tour?: TourScreen;
  t: Messages;
}

/** The screens of a role, the current one marked, and the page's guided tour. */
export function RoleNav({ role, current, tour, t }: Props) {
  const steps = tour ? tourSteps(role, tour, t) : [];
  return (
    <div className="nav-bar">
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
      {tour && steps.length > 0 && (
        <GuidedTour
          key={`${tour}-${role}`}
          storageKey={tourStorageKey(role, tour)}
          steps={steps}
          labels={{
            start: t.tour.start,
            startLabel: t.tour.startLabel,
            next: t.tour.next,
            prev: t.tour.prev,
            done: t.tour.done,
            close: t.tour.close,
            progress: t.tour.progress,
          }}
        />
      )}
    </div>
  );
}
