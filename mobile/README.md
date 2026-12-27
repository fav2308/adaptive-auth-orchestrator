# Orla app (simulated bank, Phase 5)

The phone app of **Orla**, the fictitious bank of the Phase 5 demo (ADR-0052). It runs in
**Expo Go** on iOS and Android and talks **only to the bank backend** (`bank/`). It never calls
the orchestrator and never holds any API key. **Everything is SYNTHETIC**: the app shows a
"SIMULADO" marker, and every customer, CPF, balance and code is fake.

Step 5.5: the base of the app and login from start to finish. Step 5.6: the on-device sensors
that fill `app_signals`, the consent and permission screens and the demo scenario panel. Step
5.7: the tabs (Início, Pix, Segurança, Você) and Pix end to end. Credit comes in a later step.

## Run it

You need Node 22 or later and the Expo Go app (SDK 58) on a phone, an Android emulator or an
iOS simulator.

```bash
make up                 # orchestrator + bank (demo mode, port 8100) in Docker
make mobile-install     # npm ci in mobile/
make mobile-start       # expo start: scan the QR code with Expo Go
```

The app finds the bank at `EXPO_PUBLIC_BANK_URL`. The default is `http://localhost:8100`.
`EXPO_PUBLIC_DASHBOARD_URL` (default `http://localhost:3000`) is where the demo panel's "↗"
opens a decision in the operator dashboard; it is a link only, no key.
`EXPO_PUBLIC_DEMO_PANEL=0` hides the demo panel in a build even if the bank is in demo mode.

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
- **Signals:** after the first login the app explains location (ONB-11) and typing rhythm
  (ONB-12) before any system dialog. Segurança → "O que lemos do seu celular" (SEC-40) has the
  switches, and "Ver o que foi enviado no último acesso" with the exact values of the last
  `app_signals`.
- **Demo scenarios** (bank in demo mode only): long-press the Orla mark for 2 s on the welcome
  or unlock screen, or tap "Versão 0.1.0" in Você 7 times. Turn on `travel` before logging in
  and the login is tagged `source: "scenario"` with a far geohash; a yellow "DEMO" strip stays
  above every screen until "Desligar". `new_device` forgets this phone's install id and goes
  back to the customer picker; `pix_burst` (after login) sends 5 real Pix of R$ 700,00 to a
  synthetic key, 20 s apart.
- **Idle timeout:** the session ends after 10 minutes without a request, or 12 hours after
  login, whichever comes first. The app then returns to the unlock screen with the idle notice.

## Stack and decisions

- **Expo SDK 58, React Native 0.88, React 19.3, TypeScript strict** (`noUncheckedIndexedAccess`).
  It uses only modules that ship in Expo Go: `expo-font`, `expo-secure-store`, `expo-crypto`,
  `expo-localization`, `expo-constants`, `react-native-svg`, `react-native-screens`,
  `react-native-safe-area-context`, and since 5.6 `expo-location`,
  `@react-native-community/netinfo`, `expo-device`, `expo-application`, `expo-haptics` and
  `expo-clipboard`.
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
- **`app_signals`** (`src/signals/`, ADR-0052 §2): built once per action by
  `DeviceSignalsBuilder` and sent on login, binding, account opening and Pix. Only derived
  values leave the phone:
  - `typing.*`: count, mean and stdev of the intervals between text-length changes, on the
    password pad only (and the Pix amount from 5.7). Never which key, never the text. Each
    interval is capped at 5 s, the last 256 count, fewer than 2 is `null`.
  - `touch.*`: tap count and intervals on the app's screens since the last decision. Never a
    coordinate.
  - `geo.geohash`: 5 characters (about 4.9 km), encoded on the phone from one when-in-use fix.
    The coordinates are never sent, stored or logged.
  - `network.wifi_hash`: the first 16 hex of HMAC-SHA256(install salt, SSID). The salt is 32
    random bytes per install in expo-secure-store and never leaves the phone; the SSID is
    hashed and dropped.
  - `device.*`: platform, OS major, physical (emulator), rooted (Android only), app version.
  - Every section is optional: a denied permission, a switch turned off, a timeout or an error
    sends `null` (or `permission: "denied"`), and the action goes on.
  - `schema.ts` mirrors the server's model (keys, types, ranges, cross-field rules, freshness);
    a bad section is dropped before anything is sent.
  - The last payload is kept in memory only, for SEC-40.

## Permissions and consent

- **ONB-02 privacy** comes first on an install (and once on installs from 5.5): what is read,
  what leaves the phone, what for, for how long, and that it can be turned off.
- **ONB-11 location** and **ONB-12 rhythm** come after the first login or binding, before any
  system dialog. "Agora não" and a "no" keep the app working.
- Nothing is measured before its screen: no typing or touch before ONB-02 and ONB-12, no
  location fix or Wi-Fi code before ONB-11, even if the system already granted location.
- Signals never fail a request: `collected_at` follows the bank's clock (its `Date` header);
  if the bank still refuses them (422 `INVALID_APP_SIGNALS`), or a retry comes after they went
  stale, the call is sent once more without them under a new `Idempotency-Key`.
- Location is asked "when in use" only. The geohash needs only approximate location.
- **SEC-40** has a switch for location, the Wi-Fi code and the rhythm; off sends `null`. If
  location was denied in the system, it offers to ask again or to open the settings.

### Pix walkthrough (5.7)

Log in as any customer, then:

1. **Allow.** Início → Pix (or the Pix tab → Enviar). Type a synthetic key: a phone such as
   `(11) 98765-4321`, an e-mail, a valid CPF or a random key; the field says which type it
   sees. "Continuar" looks the key up (`POST /v1/pix/keys/lookup`) and shows the masked
   recipient ("Primeiro Pix para esta pessoa" the first time). Type `5000` on the pad: amounts
   fill from the cents, so that is R$ 50,00. Review, "Enviar Pix": "Pix enviado", then
   "Ver comprovante" (SIMULADO watermark; "Compartilhar" sends text with the watermark). Back
   on Início the balance and "Atividade recente" have changed.
2. **Step-up.** What asks for a confirmation is the orchestrator's policy; a larger amount
   (e.g. R$ 4.000,00) or the demo panel's `travel` or `sim_swap` usually does. The challenge
   opens with the strip "Confirme que é você para enviar ·
   R$ … · nome". For a code, the app sends it and shows "Por SMS para (11) •••••-0001"; the
   DEMO block shows `123456`. A wrong code counts down the attempts; a failed challenge ends on
   "Este Pix não foi enviado" with "Seu dinheiro continua na sua conta."
3. **Held.** Pix that add up to more than R$ 3.000 in 24 h on a new account (`lucia`, 10
   days old, and the accounts opened in the app) go to review: "Seu Pix está em análise", "Resposta até HH:MM"
   and the amount "reservado do seu saldo". Resolve it in the operator dashboard's review
   queue; the app checks at 5, 10, 20 s and then every 30 s (and at once when it comes
   back to the foreground) and moves to "Pix enviado · Liberado depois da análise" or to
   "Este Pix não foi enviado". Left alone, the review expires: "O tempo da análise acabou".
4. **Limits.** Above R$ 5.000 per Pix the amount screen blocks with "Acima do seu limite de
   Pix durante o dia" (or "à noite", 20h–6h Brasília) and "Ajustar limite" (read-only in 5.7).
5. **No answer.** Stop the bank while a Pix is being sent: the review says "Ainda estamos
   confirmando. Seu Pix não será enviado duas vezes." and the button becomes "Tentar de novo",
   which resends the same `Idempotency-Key`; start the bank again and retry.
6. **Orchestrator down.** Stop the `api` container: a Pix is denied calmly ("Não conseguimos
   enviar agora", variant B), never sent.

Segurança lists the trusted phones, recent logins and Pix limits; actions there that the bank
does not support yet show "Em breve". Você has appearance, language, sign out and the version.

## Expo Go limits (found in 5.6)

- **iPhone: no Wi-Fi name.** Expo Go has no Wi-Fi entitlement, so `wifi_hash` is always `null`
  on iOS. The demo's `new_wifi` still sends a synthetic hash.
- **Android: the Wi-Fi name needs location.** Android 10+ gives the SSID only with location
  granted (precise location on some versions) and Wi-Fi on; otherwise it answers
  `<unknown ssid>`, read as `null`.
- **Root detection** is Android-only and experimental (`isRootedExperimentalAsync`); iOS is
  `null`.
- **The app version** comes from `app.json`: in Expo Go, `expo-application` reports Expo Go's
  own version.
- **Permissions belong to Expo Go,** not to Orla: a location grant given to another project in
  Expo Go also counts here, and the system dialog shows Expo Go's text.
- **No hardware-backed key**: the device secret and the Wi-Fi salt live in expo-secure-store.
- **No analytics or third-party SDKs that send data.** The app talks only to the bank's base
  URL.

## Layout

```
mobile/
  App.tsx                 -> src/Root.tsx (fonts, bootstrap, providers, navigator)
  src/api/                bank client, error mapping, idempotency, session
  src/device/             install credential, secure-store and crypto ports, base64url
  src/flow/               AuthFlow (login, binding, challenge; no React), PixFlow (one
                          Idempotency-Key per confirm), HeldPoller, prefs, bootstrap
  src/pix/                key detection, day/night period, statement rows (pure)
  src/navigation/         native stack, routes (screens wired to the flow), outcome -> route,
                          tabs.tsx (tab bar + security routes), pixRoutes.tsx
  src/screens/            prop-driven screens: splash, welcome, picker, password, binding,
                          replace phone, challenge (OTP, face, password), 503, denied, review,
                          bound, home and statement, Você, security/ (hub, devices,
                          logins, limits), pix/ (hub, key, recipient, amount, review,
                          sent, receipt, denied, held)
  src/ui/                 tokens-only components: Button, Text, Banner, PinPad, OtpInput, ...
  src/i18n/ src/theme/ src/format/
  src/signals/            app-signals-v1: sensor ports and Expo adapters, cadence, geohash,
                          HMAC, the allowlist, the builder, settings, the last payload
  src/demo/               DEMO-01 panel, banner, scenarios, pix_burst
```

## Web: a recording target, not a product

The app also builds for the web (`npx expo export --platform web`), **only** so that
`make demo-video` can record it headless next to the dashboard (step 5.9). It is not a product:
it is not published, not supported, and not part of the security model.

- `react-dom`, `react-native-web` and `@expo/metro-runtime` are at the versions Expo SDK 58
  pins (`expo/bundledNativeModules.json`, the same list `npx expo install` reads).
- Three files have a `.web.ts` twin that Metro picks only for `--platform web`, so the phone
  bundle never contains them:
  - `src/signals/expoSensors.web.ts`: no sensors. Every section degrades to `null` (or
    `unavailable`), as on a phone that says no. The demo panel's scenarios still fill theirs.
  - `src/device/expo.web.ts`: an in-memory secure store (a browser has none). A reload is a new
    install; nothing goes to localStorage or cookies.
  - `src/ui/haptics.web.ts`: no haptics.
- The bank has no CORS, on purpose. The recorder serves the export and the bank on one origin
  (`demo/serve-app.mjs`) and builds the export with `EXPO_PUBLIC_BANK_URL` set to that origin.
- In a web recording the trace shows the device section as "não enviada" and the location
  permission as unavailable; on a phone they come from the real sensors.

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
  - the signals: geohash and HMAC known vectors, cadence statistics, the allowlist, the
    builder (permissions, switches, scenarios), a privacy test over every request body;
  - the consent, permission, SEC-40 and demo panel screens;
  - Pix: every outcome screen, one `Idempotency-Key` per confirm reused on retry, the 422
    resend, the held-Pix polling and its stop conditions, the amount pad (cents first, max,
    paste), the statement refresh after a Pix, the tabs, amounts read as currency;
  - render and accessibility tests of every screen;
  - end-to-end flows through the real navigator against a fake bank.
- The coverage floor is 90% of statements, branches, functions and lines (CLAUDE.md).
- The CI job `mobile` runs the same checks. It also fails if an `aao_`/`aaop_` key appears in
  the app's source or in its exported bundle (`npm run check:bundle`, an offline
  `expo export`).
