"use client";

import { Icon } from "@/components/Icon";

import { EVENTS } from "./keys";
import { useIsMac } from "./platform";

/** The sidebar's search field look-alike: opens the palette. */
export function PaletteButton({ label, title }: { label: string; title: string }) {
  const mac = useIsMac();
  return (
    <button
      type="button"
      className="search-button"
      title={title}
      aria-keyshortcuts="Control+K Meta+K"
      onClick={() => window.dispatchEvent(new Event(EVENTS.palette))}
      data-tour="palette"
    >
      <Icon name="search" size={14} />
      <span>{label}</span>
      <kbd className="kbd" aria-hidden="true">
        {mac ? "⌘" : "Ctrl"} K
      </kbd>
    </button>
  );
}

/** The page bar's "?" button: opens the keyboard shortcuts. */
export function ShortcutsButton({ label }: { label: string }) {
  return (
    <button
      type="button"
      className="button button--ghost icon-button"
      aria-label={label}
      title={label}
      aria-keyshortcuts="Shift+?"
      onClick={() => window.dispatchEvent(new Event(EVENTS.help))}
    >
      <Icon name="keyboard" size={15} />
    </button>
  );
}
