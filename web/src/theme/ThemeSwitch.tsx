"use client";

import { useEffect, useState, useTransition } from "react";

import { Icon, type IconName } from "@/components/Icon";

import { setTheme } from "./actions";
import { THEMES, type Theme } from "./theme";

const ICON: Record<Theme, IconName> = { dark: "moon", light: "sun", system: "monitor" };

interface Props {
  theme: Theme;
  labels: { label: string } & Record<Theme, string>;
}

/** Three-way choice: dark, light or the system's. Applied at once; saved in a cookie. */
export function ThemeSwitch({ theme, labels }: Props) {
  const [current, setCurrent] = useState<Theme>(theme);
  const [, startTransition] = useTransition();

  // Apply the choice to the page at once; the cookie makes the next server render agree.
  useEffect(() => {
    document.documentElement.dataset.theme = current;
  }, [current]);

  function choose(next: Theme) {
    setCurrent(next);
    startTransition(async () => {
      await setTheme(next);
    });
  }

  return (
    <div className="segmented" role="group" aria-label={labels.label}>
      {THEMES.map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={current === option}
          aria-label={labels[option]}
          title={labels[option]}
          className="segmented__option"
          onClick={() => choose(option)}
        >
          <Icon name={ICON[option]} />
        </button>
      ))}
    </div>
  );
}
