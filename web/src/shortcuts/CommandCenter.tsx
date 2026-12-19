"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, useTransition, type KeyboardEvent } from "react";

import { searchPalette } from "@/app/actions/search";
import { Icon, type IconName } from "@/components/Icon";
import { navFor } from "@/components/shell/nav";
import { setLocale } from "@/i18n/actions";
import { format, otherLocale, type Locale, type Messages } from "@/i18n/messages";
import { maskCpfInput } from "@/lib/cpf";
import type { OperatorRole } from "@/lib/ops";
import { NO_ANSWER, type SearchAnswer } from "@/lib/search-types";
import { setTheme } from "@/theme/actions";
import { applyTheme, type Theme } from "@/theme/theme";

import { EVENTS, isTyping, keyAction, markShortcutsReady, matches, nextRow } from "./keys";
import { useIsMac } from "./platform";
import { keyLabel, shortcutsFor } from "./shortcuts";

export interface CommandLabels {
  nav: Messages["nav"];
  palette: Messages["palette"];
  /** The outcome names, for the decisions a CPF or a case id finds. */
  outcome: Messages["case"]["outcome"];
  shortcuts: Messages["shortcuts"];
  switchTo: string;
}

interface Props {
  role: OperatorRole | null;
  locale: Locale;
  labels: CommandLabels;
}

type Group = keyof Messages["palette"]["groups"];

interface Command {
  id: string;
  group: Group;
  icon: IconName;
  label: string;
  detail?: string;
  run: () => void;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SEARCH_DELAY_MS = 200;
const SEQUENCE_MS = 1500;

/** Open, close and keep a <dialog> in step with React state (Esc closes it natively). */
function useDialog(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.hasAttribute("open")) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    } else if (!open && dialog.hasAttribute("open")) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [open]);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.addEventListener("close", onClose);
    return () => dialog.removeEventListener("close", onClose);
  }, [onClose]);
  return ref;
}

/**
 * The palette (⌘K / Ctrl+K), the shortcuts help ("?") and the keyboard listener (ADR-0043).
 * Lives once, in the root layout.
 */
export function CommandCenter({ role, locale, labels }: Props) {
  const router = useRouter();
  const [, startTransition] = useTransition();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [answer, setAnswer] = useState<SearchAnswer>(NO_ANSWER);
  const [searching, setSearching] = useState(false);
  const pendingG = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const request = useRef(0);
  const p = labels.palette;

  const closePalette = useMemo(() => () => setPaletteOpen(false), []);
  const closeHelp = useMemo(() => () => setHelpOpen(false), []);
  const paletteRef = useDialog(paletteOpen, closePalette);
  const helpRef = useDialog(helpOpen, closeHelp);

  // After the dialog is shown (effects run in order), the search field takes the focus.
  useEffect(() => {
    if (paletteOpen) inputRef.current?.focus();
  }, [paletteOpen]);

  function openPalette() {
    setHelpOpen(false);
    setQuery("");
    setAnswer(NO_ANSWER);
    setActive(0);
    setPaletteOpen(true);
  }

  // Keys anywhere on the page, and the buttons that open the palette or the help.
  useEffect(() => {
    let timer: number | undefined;
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing) return;
      const action = keyAction(event, {
        pendingG: pendingG.current,
        typing: isTyping(event.target),
        role,
      });
      pendingG.current = false;
      window.clearTimeout(timer);
      if (action.type === "palette") {
        event.preventDefault();
        if (paletteRef.current?.hasAttribute("open")) setPaletteOpen(false);
        else openPalette();
        return;
      }
      // With a dialog or the guided tour open, that has the keyboard.
      if (document.querySelector("dialog[open]")) return;
      if (document.querySelector(".driver-popover")) return;
      switch (action.type) {
        case "pending":
          pendingG.current = true;
          timer = window.setTimeout(() => (pendingG.current = false), SEQUENCE_MS);
          return;
        case "help":
          event.preventDefault();
          setHelpOpen(true);
          return;
        case "tour":
          window.dispatchEvent(new Event(EVENTS.tour));
          return;
        case "go":
          event.preventDefault();
          router.push(action.href);
          return;
        case "row": {
          const rows = [...document.querySelectorAll<HTMLElement>("[data-row-link]")];
          const index = nextRow(rows.indexOf(document.activeElement as HTMLElement), action.step, rows.length);
          if (index < 0) return;
          event.preventDefault();
          rows[index]!.focus();
          rows[index]!.scrollIntoView?.({ block: "nearest" });
          return;
        }
        case "hotkey": {
          const target = document.querySelector<HTMLElement>(`[data-hotkey="${action.key}"]`);
          if (!target) return;
          event.preventDefault();
          target.click();
          if (target instanceof HTMLInputElement) target.focus();
          return;
        }
      }
    }
    const onPalette = () => openPalette();
    const onHelp = () => {
      setPaletteOpen(false);
      setHelpOpen(true);
    };
    window.addEventListener("keydown", onKey);
    markShortcutsReady(true);
    window.addEventListener(EVENTS.palette, onPalette);
    window.addEventListener(EVENTS.help, onHelp);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
      markShortcutsReady(false);
      window.removeEventListener(EVENTS.palette, onPalette);
      window.removeEventListener(EVENTS.help, onHelp);
    };
  }, [role, router, paletteRef, helpRef]);

  // Search what the role may see, on the server, a moment after typing stops.
  useEffect(() => {
    const q = query.trim();
    if (!paletteOpen || !role || q.length < 2) return;
    const id = ++request.current;
    const timer = window.setTimeout(() => {
      setSearching(true);
      searchPalette(q)
        .catch(() => NO_ANSWER)
        .then((found) => {
          if (request.current !== id) return;
          setAnswer(found);
          setSearching(false);
        });
    }, SEARCH_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [query, role, paletteOpen]);

  function chooseTheme(theme: Theme) {
    applyTheme(theme);
    startTransition(async () => {
      await setTheme(theme);
      router.refresh();
    });
  }

  const commands = useMemo<Command[]>(() => {
    const go = (href: string) => () => router.push(href);
    const all: Command[] = [];
    const q = query.trim();
    if (role === "analyst" && UUID.test(q)) {
      all.push({
        id: `open-${q}`,
        group: "cases",
        icon: "enter",
        label: format(p.openCase, { event: q.slice(0, 8).toLowerCase() }),
        run: go(`/reviews/${q.toLowerCase()}`),
      });
    }
    for (const hit of answer.hits) {
      if (hit.kind === "customer" || hit.kind === "decision") {
        const outcome = labels.outcome[hit.outcome as keyof typeof labels.outcome] ?? hit.outcome;
        all.push({
          id: `${hit.kind}-${hit.eventId}`,
          group: hit.kind === "customer" ? "customer" : "decisions",
          icon: hit.pending ? "queue" : "trace",
          label: format(hit.pending ? p.pendingHit : p.decisionHit, { event: hit.eventId.slice(0, 8) }),
          detail: `${hit.consumerId} · ${hit.useCase} · ${outcome}`,
          run: go(hit.pending ? `/reviews/${hit.eventId}` : `/decisions/${hit.eventId}`),
        });
      } else if (hit.kind === "case") {
        if (UUID.test(q) && hit.eventId.toLowerCase() === q.toLowerCase()) continue;
        all.push({
          id: `case-${hit.eventId}`,
          group: "cases",
          icon: "queue",
          label: format(p.caseHit, { event: hit.eventId.slice(0, 8) }),
          detail: `${hit.consumerId} · ${hit.useCase} · ${format(p.score, { score: hit.score })}`,
          run: go(`/reviews/${hit.eventId}`),
        });
      } else if (hit.kind === "costCenter") {
        all.push({
          id: `cc-${hit.costCenter}`,
          group: "costCenters",
          icon: "coins",
          label: hit.costCenter,
          detail: hit.businessUnit,
          run: go(`/showback#cc-${encodeURIComponent(hit.costCenter)}`),
        });
      }
    }
    const fixed: Command[] = [
      ...navFor(role).flatMap(({ items }) =>
        items.map((item) => ({
          id: `go-${item.id}`,
          group: "navigate" as const,
          icon: item.icon,
          label: labels.nav[item.id],
          run: go(item.href),
        })),
      ),
      {
        id: "tour",
        group: "actions",
        icon: "play",
        label: p.commands.tour,
        run: () => window.dispatchEvent(new Event(EVENTS.tour)),
      },
      {
        id: "shortcuts",
        group: "actions",
        icon: "keyboard",
        label: p.commands.shortcuts,
        run: () => setHelpOpen(true),
      },
      { id: "theme-dark", group: "actions", icon: "moon", label: p.commands.themeDark, run: () => chooseTheme("dark") },
      { id: "theme-light", group: "actions", icon: "sun", label: p.commands.themeLight, run: () => chooseTheme("light") },
      {
        id: "theme-system",
        group: "actions",
        icon: "monitor",
        label: p.commands.themeSystem,
        run: () => chooseTheme("system"),
      },
      {
        id: "language",
        group: "actions",
        icon: "globe",
        label: labels.switchTo,
        run: () =>
          startTransition(async () => {
            await setLocale(otherLocale(locale));
            router.refresh();
          }),
      },
    ];
    return [...all, ...fixed.filter((command) => matches(command.label, q))];
    // chooseTheme only uses stable setters and the router.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, answer, role, locale, labels, router]);

  const current = commands.length === 0 ? -1 : Math.min(active, commands.length - 1);

  function run(command: Command | undefined) {
    if (!command) return;
    setPaletteOpen(false);
    command.run();
  }

  function onInputKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (commands.length === 0) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive((current + step + commands.length) % commands.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      run(commands[current]);
    }
  }

  const optionId = (index: number) => `palette-option-${index}`;
  const groupHeading = (group: Group) =>
    group === "customer" && answer.maskedCpf !== null
      ? format(p.customerOf, { cpf: answer.maskedCpf })
      : p.groups[group];
  let lastGroup: Group | null = null;

  return (
    <>
      <dialog ref={paletteRef} className="palette" aria-label={p.title}>
        {paletteOpen && (
          <>
            <div className="palette__search">
              <Icon name="search" />
              <input
                ref={inputRef}
                role="combobox"
                aria-expanded="true"
                aria-controls="palette-list"
                aria-activedescendant={current >= 0 ? optionId(current) : undefined}
                aria-autocomplete="list"
                aria-label={p.title}
                placeholder={role === "analyst" ? p.placeholderAnalyst : p.placeholder}
                value={query}
                maxLength={64}
                inputMode="search"
                autoComplete="off"
                spellCheck={false}
                onChange={(event) => {
                  // The analyst may type a CPF: its digits are shown as 000.000.000-00.
                  const raw = event.target.value;
                  const value = role === "analyst" ? maskCpfInput(raw) : raw;
                  setQuery(value);
                  setActive(0);
                  if (value.trim().length < 2) {
                    request.current++;
                    setAnswer(NO_ANSWER);
                    setSearching(false);
                  }
                }}
                onKeyDown={onInputKey}
              />
            </div>
            <ul id="palette-list" role="listbox" aria-label={p.title} className="palette__list">
              {commands.map((command, index) => {
                const heading = command.group !== lastGroup ? groupHeading(command.group) : null;
                lastGroup = command.group;
                return (
                  <li key={command.id} role="presentation">
                    {heading && (
                      <p className="palette__group" aria-hidden="true">
                        {heading}
                      </p>
                    )}
                    <div
                      id={optionId(index)}
                      role="option"
                      aria-selected={index === current}
                      className="palette__option"
                      onMouseMove={() => index !== current && setActive(index)}
                      onClick={() => run(command)}
                    >
                      <Icon name={command.icon} />
                      <span className="palette__label">{command.label}</span>
                      {command.detail && <span className="palette__detail">{command.detail}</span>}
                    </div>
                  </li>
                );
              })}
            </ul>
            <p className="palette__status" role="status">
              {searching
                ? p.searching
                : answer.invalidCpf
                  ? p.invalidCpf
                  : answer.maskedCpf !== null && answer.hits.length === 0
                    ? format(p.noCustomer, { cpf: answer.maskedCpf })
                    : commands.length === 0
                      ? p.empty
                      : ""}
            </p>
            <p className="palette__hint">{p.hint}</p>
          </>
        )}
      </dialog>
      <dialog ref={helpRef} className="shortcuts" aria-labelledby="shortcuts-title">
        {helpOpen && <ShortcutsHelp role={role} labels={labels.shortcuts} onClose={closeHelp} />}
      </dialog>
    </>
  );
}

function ShortcutsHelp({
  role,
  labels,
  onClose,
}: {
  role: OperatorRole | null;
  labels: Messages["shortcuts"];
  onClose: () => void;
}) {
  const mac = useIsMac();
  return (
    <>
      <div className="shortcuts__head">
        <h2 id="shortcuts-title">{labels.title}</h2>
        <button type="button" className="button button--ghost" onClick={onClose} autoFocus>
          {labels.close}
        </button>
      </div>
      {shortcutsFor(role).map(({ group, items }) => (
        <section key={group} aria-labelledby={`shortcuts-${group}`}>
          <h3 id={`shortcuts-${group}`}>{labels.groups[group]}</h3>
          <dl className="shortcuts__list">
            {items.map((item) => (
              <div key={item.id}>
                <dt>{labels.items[item.id]}</dt>
                <dd>
                  {item.keys.map((combo, index) => (
                    <span key={combo.join("+")}>
                      {index > 0 && <span className="muted"> {labels.or} </span>}
                      {combo.map((key, position) => (
                        <span key={key}>
                          {position > 0 && combo[0] !== "mod" && (
                            <span className="muted"> {labels.then} </span>
                          )}
                          {position > 0 && combo[0] === "mod" && " + "}
                          <kbd className="kbd">{keyLabel(key, mac)}</kbd>
                        </span>
                      ))}
                    </span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
      <p className="notice notice--info">{labels.note}</p>
    </>
  );
}
