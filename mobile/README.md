# Orla app (simulated bank, Phase 5)

The phone app of **Orla**, the fictitious bank of the Phase 5 demo (ADR-0052). It runs in
**Expo Go** on iOS and Android and talks **only to the bank backend** (`bank/`). It never calls
the orchestrator and never holds any API key. **Everything is SYNTHETIC**: the app shows a
"SIMULADO" marker, and every customer, CPF, balance and code is fake.

Step 5.5 (this step): the base of the app and login from start to finish. Sensors and the demo
scenario panel come in 5.6, and Pix in 5.7.

## Run it

You need Node 22 or later and the Expo Go app (SDK 58) on a phone, an Android emulator or an
iOS simulator.

```bash
make up                 # orchestrator + bank (demo mode, port 8100) in Docker
make mobile-install     # npm ci in mobile/
make mobile-start       # expo start: scan the QR code with Expo Go
```

The app finds the bank at `EXPO_PUBLIC_BANK_URL`. The default is `http://localhost:8100`.

| Where the app runs                 | `EXPO_PUBLIC_BANK_URL`                                                 |
| ---------------------------------- | ---------------------------------------------------------------------- |
| iOS simulator, on the same machine | default (`http://localhost:8100`)                                      |
| Android emulator                   | `http://10.0.2.2:8100`                                                 |
| A real phone                       | `http://<this machine's LAN IP>:8100`, e.g. `http://192.168.0.10:8100` |

On a real phone, `localhost` is the phone itself. Put the phone and the computer on the same
Wi-Fi, use the computer's LAN IP, and allow port 8100 through the computer's firewall.
Example: `EXPO_PUBLIC_BANK_URL=http://192.168.0.10:8100 make mobile-start`. Expo puts
`EXPO_PUBLIC_*` values into the bundle, so only public values may go there.

### Synthetic credentials (public on purpose, see `bank/README.md`)

| What                             | Value                                                                       |
| -------------------------------- | --------------------------------------------------------------------------- |
| Customers                        | `marina`, `joao`, `ana`, `pedro`, `lucia` (picked from a list, never typed) |
| Password of every customer       | `2468`                                                                      |
| Code by SMS or WhatsApp          | `123456`. In demo mode the app shows it in a yellow "DEMO" block            |
| Face check (no camera in 5.5)    | choose `capture-demo-ok` (passes) or `capture-demo-spoof` (fails)           |
| Selfie against the document base | `capture-demo-bureau-ok` passes                                             |

What to try:

- **First login on this phone:** "Já tenho conta", pick a customer and type `2468`. The bank
  answers `INSTALL_NOT_BOUND`, so the app explains binding (LOG-12) and binds this phone. That
  is a `profile_change` decision, usually a face check.
- **Third phone:** a customer can have up to 2 bound phones. A third asks which one to replace
  (LOG-13).
- **Bound phone:** reopen the app. It greets you by name and asks for the password (LOG-01).
- **Orchestrator down:** stop the `api` container. Login shows the calm "Não conseguimos
  confirmar seu acesso agora" screen (LOG-05). "Tentar de novo" sends the same request again,
  with the same `Idempotency-Key`; the answer then shows on the screen that made the call.
- **Idle timeout:** the session ends after 10 minutes without a request, or 12 hours after
  login, whichever comes first. The app then returns to the unlock screen with the idle notice.

## Stack and decisions

- **Expo SDK 58, React Native 0.88, React 19.3, TypeScript strict** (`noUncheckedIndexedAccess`).
  It uses only modules that ship in Expo Go: `expo-font`, `expo-secure-store`, `expo-crypto`,
  `expo-localization`, `expo-constants`, `react-native-svg`, `react-native-screens` and
  `react-native-safe-area-context`.
- **Navigation: React Navigation (native stack), not expo-router.**
  - Login is a state machine. Each screen depends on the bank's last answer (not bound,
    challenge, deny, 503), not on a URL.
  - Explicit, typed routes keep that machine in one file (`src/navigation/`).
  - There is no URL linking. A deep link cannot open a step of the login flow or carry its
    state.
  - Secrets (the password between login and binding, the challenge's flow token) live in
    memory (`PendingStore`), never in route params.
  - expo-router uses the same native stack underneath. File-based routes would add URLs we
    do not want.
- **Design tokens:** `src/theme/tokens.ts` is the designer's file copied byte for byte, and a
  test checks it. Light and dark themes follow the OS.
- **Fonts:** Inter and JetBrains Mono come from `@expo-google-fonts`. They are bundled, never
  fetched, one weight per import.
- **Logo:** `OrlaMark` draws the mark with react-native-svg. The wordmark is outlined to paths
  from Inter Bold, so it never depends on an installed font. App icons are drawn from the
  same geometry.
- **Text:** `src/i18n/pt-BR.json` and `en-US.json` are the copywriter's files, unchanged. A test
  checks that they match `docs/design/mobile/copy/` exactly.
  - Messages use ICU (`intl-messageformat`).
  - The locale comes from the device: `pt*` gives pt-BR, `en*` gives en-US, and anything else
    falls back to pt-BR.
  - If the JS engine lacks `Intl.PluralRules`, a two-locale fallback handles plurals.
  - Money is formatted from the decimal string, never through a float (`src/format/money.ts`).
- **Accessibility:**
  - Touch targets are at least 48 pt.
  - Every style has a font-scaling cap from the tokens, and screens scroll and reflow.
  - Headers, buttons, radios and switches have roles and labels.
  - Errors are alerts, and progress is a polite live region.
  - The OTP entry is a single labelled field ("Código de 6 dígitos").
  - The SIMULADO marker is read as "Ambiente simulado...".

## Security model in the app

- **Device credential** (`src/device/credential.ts`):
  - On first launch the app creates `install_id` (a UUIDv4) and `device_secret` (32 bytes from
    `expo-crypto`, base64url without padding). Both are kept in `expo-secure-store`, on this
    device only.
  - `device_secret` is sent only to `POST /v1/bindings`.
  - At login the app sends `device_secret_sha256`: the lowercase hex SHA-256 of the raw 32
    bytes. A test checks it against a known vector.
- **Idempotency** (`src/api/idempotency.ts`):
  - Each user action gets one `Idempotency-Key` (UUIDv4) and a frozen body.
  - A retry resends the same key and the same bytes. This covers network errors, timeouts,
    `409 IDEMPOTENCY_REQUEST_IN_PROGRESS` and the 503 screen's retry.
  - A new tap is a new action with a new key.
  - A replayed login whose session has ended (`401 SESSION_EXPIRED`) is sent again with a new
    key, as `bank/README` asks.
- **Session:**
  - The token is kept in memory only.
  - The session ends after the bank's `idle_timeout_seconds` or after 12 hours.
  - The app checks this every 15 s and when it returns to the foreground. Any 401 also ends
    the session and returns to login.
- **Errors:** the app maps every bank error to copywriter text (`src/api/errors.ts`). A raw code
  or message never reaches a screen. The customer sees only the `why_category` sentence, never
  a reason code.
- **`app_signals`:** none are sent in 5.5, and the field is left out. The `app-signals-v1` types,
  the `AppSignalsBuilder` interface and an allowlist check are in `src/signals/`, ready for 5.6.
- **No analytics or third-party SDKs that send data.** The app talks only to the bank's base
  URL.

## Layout

```
mobile/
  App.tsx                 -> src/Root.tsx (fonts, bootstrap, providers, navigator)
  src/api/                bank client, error mapping, idempotency, session
  src/device/             install credential, secure-store and crypto ports, base64url
  src/flow/               AuthFlow (login, binding, challenge; no React), bootstrap, services
  src/navigation/         native stack, routes (screens wired to the flow), outcome -> route
  src/screens/            prop-driven screens: splash, welcome, picker, password, binding,
                          replace phone, challenge (OTP, face, password), 503, denied, review,
                          bound, home
  src/ui/                 tokens-only components: Button, Text, Banner, PinPad, OtpInput, ...
  src/i18n/ src/theme/ src/format/ src/signals/
```

## Checks

```bash
make mobile-check       # npm run check: ESLint + Prettier, tsc --noEmit, Jest with coverage
cd mobile && npm test   # Jest only (headless, every native module and the bank mocked)
```

- The tests cover:
  - the client (idempotency, retries, error mapping, session expiry);
  - the credential (known SHA-256 vector);
  - i18n parity with the docs and ICU placeholders in both locales;
  - money and dates;
  - the signals allowlist;
  - render and accessibility tests of every screen;
  - end-to-end flows through the real navigator against a fake bank.
- The coverage floor is 90% of statements, branches, functions and lines (CLAUDE.md).
- The CI job `mobile` runs the same checks. It also fails if an `aao_`/`aaop_` key appears in
  the app's source or in its exported bundle (`npm run check:bundle`, an offline
  `expo export`).
