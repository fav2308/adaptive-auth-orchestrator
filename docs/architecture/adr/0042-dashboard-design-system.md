# ADR-0042: Dashboard design system: tokens for dark and light, an app shell, self-hosted fonts
**Status:** Accepted · **Date:** 2026-12-18

## Context
The product owner did not approve the first look of the operator dashboard (ADR-0040). The
benchmark is the review desks and decision consoles of the fraud and orchestration market:
an operations console that analysts read for hours, where deadlines, risk and the agent's
suggestion must be told apart at a glance. A clickable prototype (redesign step D0) was
approved. This ADR fixes the visual foundation (step D1); later steps (command palette, case
desk v2, decision trace, dashboards, cost explorer, policy viewer) build on it.

## Decision
1. **Tokens, not colours.** Every colour in `web/src/app/globals.css` is a CSS custom
   property with a light and a dark value written once with `light-dark()`. Components use
   tokens only. Each hue has one meaning everywhere:
   - **blue (accent)**: action, navigation, step-up;
   - **amber (warning)**: a deadline running, an alert at 80%;
   - **red (danger)**: fraud, a deadline passed, over budget;
   - **green (ok)**: legitimate, within budget;
   - **lilac (ai)**: anything an agent wrote. It is a suggestion, never a decision, so it
     never uses the accent colour of an action.
2. **Three themes: dark (default), light and system.** `<html data-theme>` sets
   `color-scheme`, which picks the token values. The choice is kept in the cookie `aao_theme`
   (not personal data; one year), so the server renders the right theme with no flash. The
   switch applies the change at once and saves it through a server action. Dark is the default
   because the dashboard is an operations console, often next to other dark tools.
3. **An app shell.** The root layout renders a fixed sidebar: product, an environment badge
   ("SYNTHETIC"), the operator card (who the key belongs to and the role), the role's screens
   in groups, and the theme and language switches. The operator is asked for once per request
   (React `cache` around `/ops/me`), shared by the layout and the page. If the API cannot say
   who the key is, the sidebar shows only the glossary and the page explains the error. Each
   page starts with a bar: a breadcrumb trail and the screen's guided tour button.
4. **Fonts are self-hosted**: Inter and JetBrains Mono from `@fontsource-variable` (OFL-1.1),
   bundled at build time. No call to a font CDN at build or run time; the dashboard works on
   a closed network. Monospace is for identifiers (event ids, reason codes, versions).
5. **Accessibility is part of the system**: a visible focus ring from a token, a skip link to
   the content, `aria-current` on the current screen, `aria-pressed` on the theme buttons, no
   meaning by colour alone (every coloured state also has text), and no animation with
   `prefers-reduced-motion`. The tokens keep text contrast at WCAG AA in both themes.
6. **No component library and no CSS framework.** The screens are few and their markup is
   ours; a library would add weight and a second visual language. Icons are a small inline
   SVG set (`Icon.tsx`).

## Consequences
- A new screen gets the look by using the classes and tokens; a new colour needs a token
  with both values and a meaning from the list above.
- The guided tour markers (ADR-0041) moved with the markup: the operator card and the
  language switch are in the sidebar. The unit tests render each screen with the sidebar and
  fail if a marker is missing; Playwright checks the tours, navigation and the theme cookie.
- `light-dark()` needs a 2024 browser (Chrome 123, Firefox 120, Safari 17.5). This is an
  internal console, so that is acceptable.
