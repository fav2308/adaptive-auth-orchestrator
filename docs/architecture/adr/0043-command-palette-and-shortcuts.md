# ADR-0043: Command palette and keyboard shortcuts in the dashboard
**Status:** Accepted · **Date:** 2026-12-18

## Context
Analysts work a queue against the clock of a held Pix; FinOps moves between months and cost
centers. The consoles used as a benchmark are driven from the keyboard: a palette to jump to
anything, and short keys for the frequent moves. Redesign step D2 adds both on top of the
design system (ADR-0042). A key press must never take a decision for the analyst.

## Decision
1. **A palette on ⌘K / Ctrl+K** (and the sidebar's "Search" button) lists:
   - the role's screens;
   - actions: open the screen's guided tour, show the shortcuts, choose the theme, switch the
     language;
   - for the analyst, the cases in the queue that match the event id (prefix), consumer,
     use case or reason code; a full event id opens that case directly;
   - for FinOps, the cost centers of the current month that match code or business unit.
2. **The search runs on the server**, in a server action, with the operator key (ADR-0040):
   the role's own API answers it. Nothing is indexed or cached in the browser, and the hits
   carry only ids, names and the score: no personal data. An API error gives no hits; the
   palette still has its commands. Queries are 2 to 64 characters, at most 8 hits.
3. **Shortcuts** (the "?" key lists them, per role):
   - anywhere: `?` help, `g` then `h` / `q` / `s` / `g` to go home, to the queue, the
     showback or the glossary (only the role's screens), `t` the screen's tour;
   - queue: `j` / `k` move between cases, `Enter` opens one;
   - case: `1` / `2` / `3` **choose** Legitimate, Fraud or Inconclusive. They never record:
     recording a verdict still needs the button (and, in D3, a confirmation);
   - showback: `[` / `]` previous and next month.

   Single-key shortcuts are off while the focus is in a text field, while a dialog is open
   and while the guided tour is open. A page declares what a key presses with
   `data-hotkey` (and `aria-keyshortcuts`), so the listener holds no screen logic.
4. **Native `<dialog>`** for the palette and the help: focus is kept inside, Esc closes and
   focus returns. The palette is an ARIA combobox with a listbox
   (`aria-activedescendant`); the matching ignores case and accents.
5. The key mapping is a pure function (`src/shortcuts/keys.ts`) with unit tests;
   Playwright covers the palette and the keys end to end.

## Consequences
- A new screen adds its shortcuts by marking elements with `data-hotkey` and listing them
  in `shortcutsFor`, with the texts in both dictionaries.
- The palette makes one API call per pause in typing (200 ms debounce); the queue is at
  most 200 cases (ADR-0039), so filtering on the server needs no new endpoint.
