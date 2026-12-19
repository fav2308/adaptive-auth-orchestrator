import type { ReactNode } from "react";

/**
 * A table that may scroll sideways on a narrow screen. It takes the keyboard focus and is a
 * named region, so a keyboard user can reach and scroll it (WCAG 2.1.1).
 */
export function TableWrap({
  label,
  tour,
  children,
}: {
  label: string;
  /** Its `data-tour` marker, when a tour step points at it. */
  tour?: string;
  children: ReactNode;
}) {
  return (
    // A scrollable region must be focusable; its name says which table it holds.
    <div
      className="table-wrap"
      role="region"
      aria-label={label}
      tabIndex={0}
      data-tour={tour}
    >
      {children}
    </div>
  );
}
