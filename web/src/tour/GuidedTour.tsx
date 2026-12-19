"use client";

import { driver, type DriveStep } from "driver.js";
import "driver.js/dist/driver.css";
import { useCallback, useEffect } from "react";

import { Icon } from "@/components/Icon";
import { EVENTS } from "@/shortcuts/keys";

import { hasSeen, markSeen } from "./seen";
import { anchorSelector, type TourStep } from "./tours";

export interface TourLabels {
  start: string;
  startLabel: string;
  next: string;
  prev: string;
  done: string;
  close: string;
  progress: string;
}

interface Props {
  storageKey: string;
  steps: TourStep[];
  labels: TourLabels;
}

/** Wait for the page to settle before the first automatic tour. */
const AUTO_START_MS = 400;

/** The steps whose element is on the page; a required step without it is kept centered. */
export function presentSteps(steps: TourStep[], root: ParentNode = document): DriveStep[] {
  return steps
    .filter((step) => !step.optional || (step.anchor && root.querySelector(anchorSelector(step.anchor))))
    .map((step) => {
      const element = step.anchor ? root.querySelector(anchorSelector(step.anchor)) : null;
      return {
        element: element ?? undefined,
        popover: { title: step.title, description: step.body },
      };
    });
}

/**
 * The guided tour of a screen (driver.js, ADR-0041): it opens by itself the first time this
 * role visits the screen, and the button replays it. Esc or the close button skips it; the
 * arrow keys move between steps. Finishing or skipping marks it as seen.
 */
export function GuidedTour({ storageKey, steps, labels }: Props) {
  const start = useCallback(() => {
    const drive = presentSteps(steps);
    if (drive.length === 0) return;
    const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    const tour = driver({
      steps: drive,
      showProgress: true,
      progressText: labels.progress,
      nextBtnText: labels.next,
      prevBtnText: labels.prev,
      doneBtnText: labels.done,
      closeBtnLabel: labels.close,
      allowKeyboardControl: true,
      animate: !calm,
      smoothScroll: !calm,
      popoverClass: "tour-popover",
      onDestroyed: () => markSeen(storageKey),
    });
    tour.drive();
  }, [steps, labels, storageKey]);

  // The "t" shortcut and the palette's "open the tour" command (ADR-0043).
  useEffect(() => {
    window.addEventListener(EVENTS.tour, start);
    return () => window.removeEventListener(EVENTS.tour, start);
  }, [start]);

  useEffect(() => {
    if (hasSeen(storageKey)) return;
    const timer = window.setTimeout(start, AUTO_START_MS);
    return () => window.clearTimeout(timer);
  }, [storageKey, start]);

  return (
    <button
      type="button"
      className="button button--ghost tour-button"
      onClick={start}
      aria-label={labels.startLabel}
      data-tour="tour-button"
      aria-keyshortcuts="T"
    >
      <Icon name="play" size={14} /> {labels.start}
    </button>
  );
}
