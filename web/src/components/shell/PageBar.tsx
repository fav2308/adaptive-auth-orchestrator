import Link from "next/link";

import type { Messages } from "@/i18n/messages";
import type { OperatorRole } from "@/lib/ops";
import { ShortcutsButton } from "@/shortcuts/buttons";
import { GuidedTour } from "@/tour/GuidedTour";
import { tourLabels, tourSteps, tourStorageKey, type TourScreen } from "@/tour/tours";

export interface Crumb {
  label: string;
  href?: string;
}

interface Props {
  crumbs: Crumb[];
  /** The guided tour of this screen, for this role; omitted where there is none. */
  tour?: { role: OperatorRole; screen: TourScreen };
  t: Messages;
}

/** Top of the work area: where you are, and the screen's guided tour. */
export function PageBar({ crumbs, tour, t }: Props) {
  const steps = tour ? tourSteps(tour.role, tour.screen, t) : [];
  return (
    <div className="pagebar">
      <nav aria-label={t.shell.breadcrumb}>
        <ol className="crumbs">
          {crumbs.map((crumb, index) => {
            const last = index === crumbs.length - 1;
            return (
              <li key={`${index}-${crumb.label}`}>
                {crumb.href && !last ? (
                  <Link href={crumb.href}>{crumb.label}</Link>
                ) : (
                  <span aria-current={last ? "page" : undefined}>{crumb.label}</span>
                )}
              </li>
            );
          })}
        </ol>
      </nav>
      <div className="pagebar__actions">
        <ShortcutsButton label={t.shortcuts.button} />
        {tour && steps.length > 0 && (
          <GuidedTour
            key={`${tour.screen}-${tour.role}`}
            storageKey={tourStorageKey(tour.role, tour.screen)}
            steps={steps}
            labels={tourLabels(t)}
          />
        )}
      </div>
    </div>
  );
}
