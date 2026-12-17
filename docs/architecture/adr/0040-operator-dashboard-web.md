# ADR-0040: Operator dashboard: Next.js as a BFF, two languages, one role per instance
**Status:** Accepted · **Date:** 2026-12-17

## Context
Phase 4 gives FinOps and fraud analysts a UI over the operator API (ADR-0039). The product owner
decided:
- no login in v0.1: the operator key lives in the server's environment, one role per instance
  (decision A);
- the UI only records review verdicts; the policy lifecycle stays in the CLI (decision B);
- no paid hosting (decision C);
- the UI comes in **Brazilian Portuguese and US English, switched by a toggle** (decision D).

Code and docs stay in English.

## Decision
1. **`web/`: Next.js (App Router), React and TypeScript in strict mode.** It is a separate
   package with its own lint (ESLint, `eslint-config-next`), typecheck, tests (Vitest and Testing
   Library) and CI job. Dependencies are pinned to exact versions.
2. **Backend for frontend.** Pages are server components that call `/ops` from the server
   (`src/lib/ops.ts`, marked `server-only`). The operator key is read from `AAO_OPERATOR_KEY` at
   runtime and is never baked into the image or sent to the browser. CI fails if the key's prefix
   appears in the client bundle. The client only calls `/ops/*`, with `no-store` and a timeout.
   Writes go through server actions with an idempotency key.
3. **Two languages without a library.**
   - The dictionaries are typed objects: `pt-BR` is the reference, and `en-US` must have the same
     keys, or the typecheck fails. A test also checks text and placeholders.
   - The language comes from a cookie (`aao_locale`); without the cookie, from `Accept-Language`
     (any Portuguese → pt-BR, anything else → en-US); otherwise pt-BR.
   - The toggle is an accessible switch (`role="switch"`) that saves the cookie with a server
     action and re-renders.
   - Money is formatted from the API's decimal strings (no float), always in BRL. Times are shown
     in Brasília.
4. **One instance per role.** Compose runs `web-finops` (port 3100) and `web-analyst` (port 3101),
   published on localhost only, with the SYNTHETIC demo keys by default. The API seeds the demo
   operator keys in compose.
5. **Money in the browser stays decimal.** Sums shown by the UI (e.g. by category) are exact
   decimal additions of the API's strings (`src/lib/money.ts`, BigInt in 1/10 000 BRL). Amounts
   are never parsed as floats. Downloads (CSV) are fetched by the server and streamed to the
   browser, so no key travels with them.
6. **Errors are explained, not hidden:** no key configured, key refused (401/403), or API down
   each get their own message in both languages. `/api/health` reports the dashboard's own
   liveness for the container healthcheck.

## Consequences
+ The browser never holds a credential, and a consumer key cannot be used from the dashboard.
+ Adding a language means adding a dictionary; the type system lists every missing text.
− Whoever reaches an instance acts as its key. Instances must stay on a private network until
  there is login (after v0.1).
− Two containers for two roles. That is simple and explicit; a login would merge them.
