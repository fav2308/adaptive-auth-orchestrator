"use client";

import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

/** Whether the browser is on a Mac (⌘ rather than Ctrl). False on the server, so no mismatch. */
export function useIsMac(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent),
    () => false,
  );
}
