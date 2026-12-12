# Cboard PR Review Guidelines (`REVIEW.md`)

Cboard is an offline-first Augmentative and Alternative Communication (AAC) application used daily by people who cannot speak across web (PWA), Android, iOS, and Windows (Electron via Cordova). A regression in speech, tile input, offline loading, or board persistence can directly cut off a user's voice.

Focus review strictly on concrete, reachable bugs — especially the Cboard-specific invariants below.

---

## 1. Speech, TTS & App Startup (Critical Path)

- **Never block root app mounting indefinitely on TTS/platform APIs:** `window.speechSynthesis.getVoices()` and `voiceschanged` can fail to fire or hang permanently on some browsers, OSes, or headless/missing TTS engines. Any startup `await` that gates rendering children MUST have a bounded timeout and a safe error fallback so Cboard never freezes on a blank screen.
- **Guard `window.speechSynthesis` and keep voice-getter return types consistent:** `synth` / `window.speechSynthesis` may be `undefined` or not yet initialized. Platform and cloud voice getters (e.g., `_getPlatformVoices`, `_getCloudVoices`, `getVoices`) are concatenated and iterated by callers — empty, error, or unsupported branches MUST return an array `[]`, never `{}` or `undefined`.
- **No runtime/store/TTS initialization at module import time:** Do not call engine initializers, Redux store reads, or Cordova/platform bridge checks (`isCordova()`, `isAndroid()`, `isIOS()`, `isElectron()`) during top-level module evaluation.
- **Keep sync/retry locks resilient to component remounts:** `LanguageProvider` can remount `AppContainer` when locale/language updates. Single-flight locks, sync cooldown/throttle timestamps, and in-flight flags MUST NOT rely solely on component instance properties or unconditionally reset global sync locks inside every `componentDidMount`.

---

## 2. Board Synchronization & Media Persistence

- **Never delete user boards on manifest absence alone:** A remote sync manifest can be stale or partial (e.g., concurrent devices or lagging reads). Deleting a synced local board because its ID is missing from a manifest requires explicit per-ID server confirmation (or an explicit local user delete flag). Network/5xx errors during confirmation must never confirm deletion.
- **Preserve parent-child board reference integrity:** Never graduate a parent board to `SYNCED` (on create or update success) while any `tile.loadBoard` still references an unsynced local short-ID (`< 14` chars, non-default) child board. Hold the parent `PENDING` until the child receives a server ID and references are rewritten; otherwise permanently dangling folder links are saved to the server.
- **Transform default (`support@cboard.io`) and offline-created boards before pushing:** Shipped default templates (`support@cboard.io`) and boards created while logged out/offline cannot simply be PUT under their original ownership or local short IDs. Before pushing edits, they must be transformed to belong to the logged-in user (and created via POST with a new server ID, updating communicator references cleanly).
- **Sanitize and upload ALL board media fields (`tile.image`, `tile.sound`, and `board.caption`):** Cboard stores user media in three places — tile images (`tile.image`), recorded tile audio (`tile.sound`), and board cover/caption media (`board.caption`). Any media sanitizer or pre-sync upload pipeline that handles local `data:` / `filesystem:` / `blob:` URLs must handle all three fields; omitting one sends oversized base64 payloads (409/413) or loses recorded speech/captions across devices.
- **Android WebView / Cordova media upload quirks:** Passing reconstructed `File` or Cordova `File` objects directly to `FormData` can fail on Android WebView with status `0` / `0`-byte uploads. Convert local/Cordova file reads to a standard `Blob` (via `ArrayBuffer` / binary read) before uploading, and handle permanently unrecoverable missing local files gracefully so a board is not trapped `PENDING` forever.
- **Re-read fresh Redux state in async sync loops & respect concurrent edits:** Multi-step push loops can swap local IDs to server IDs mid-loop; re-read boards by ID from fresh state before each mutation, and never let a remote PULL overwrite a board that became `PENDING` while its body was in flight.

---

## 3. Packaged Apps (Cordova Android / iOS / Electron) & Offline PWA

- **Packaged-app detection & asset URLs:** At module load and for static asset URLs, use `isPackagedApp()` (not `isCordova()`, `isAndroid()`, `isIOS()`, or `isElectron()`). Remember `isPackagedApp()` only identifies packaged origins (`file://`, `app://localhost`), whereas `isCordova()` checks whether Cordova native bridges exist — do not conflate them or break web/Electron branches.
- **`file://` protocol and native device permissions:** Packaged Cordova and Electron apps run from `file://` or `app://localhost`. Calling `fetch()` on local `file://` paths (e.g., WASM, ML models, local assets) fails in Android WebView/Electron unless loaded via an XHR/blob/bundled helper. Features using camera or microphone (`getUserMedia`, eye control, audio recording) must request explicit Android runtime permissions (`CAMERA`, `RECORD_AUDIO`) via Cordova permissions APIs rather than assuming WebView grants them.
- **Offline service worker & image fallbacks:** Preserve `sw-precache-config.js` asset size limits and cache-busting rules, ensure static asset regexes in nginx/server configs don't intercept SPA routes or API endpoints, and degrade offline symbol/image fetches gracefully to cached/IndexedDB copies.
- **Chromium 93 compatibility floor (Windows Electron):** Reject JS built-ins introduced after Chromium 93 (`Array.prototype.findLast`, `structuredClone`, `Object.hasOwn`, `AbortSignal.timeout`, etc.).

---

## 4. Saved State, Board Grid & React/Redux Safety

- **Upgrading users have `undefined` for newly added persisted keys:** Always handle `undefined` when reading new nested keys in persisted Redux state (such as `navigationSettings`, `displaySettings`, `syncMeta`, `speech`), or provide a reducer migration in `src/reducers.js`.
- **Guard null/sparse tiles, board destructuring, and recursive traversals:** Persisted boards can contain `null`/`undefined` tile slots, empty `tiles` arrays, or cyclic `tile.loadBoard` references. Guard destructuring (`board || {}`), `FixedGrid` `pageItems` bounds, and recursive board walks (track visited IDs with a `Set`).
- **React, Redux & async hazards:**
  - Never pass a function expecting data arguments directly as `onClick={fn}` (React passes a `SyntheticEvent` as the first argument).
  - Always guard `componentDidUpdate` side effects/dispatches with previous-prop/state comparisons to prevent infinite render/network loops.
  - Do not use `async` callbacks inside `.forEach` when callers expect completion, and do not swallow errors silently in Axios response interceptors or `catch` blocks.
  - Reset controlled dialog/modal form state cleanly when closed via Cancel, backdrop click, or Escape.

---

## 5. Cross-File Contracts, i18n, Accessibility & Security

- **Verify callers on signature or export changes:** When reordering, adding, or removing parameters of an exported helper, renaming a Redux action payload key, or removing a named export, verify all callers/imports across the codebase are updated consistently.
- **Translations & symbol compatibility:** Never delete or rename `public/symbols/` assets or `symbol.*`, `cboard.symbol.*`, `cboard.board.*`, or `cboard.vocalization.*` keys, and verify removed/renamed message IDs are not still referenced by other components.
- **Dark mode & accessibility:** Overlays, modals, tooltips, and guided tours (e.g., Joyride) must honor Cboard's dark theme (never hardcode light-only colors like `#eee`/`#fff`/`#333` that ruin dark-mode contrast), preserve keyboard/switch-scanning access, and provide localized accessible labels.
- **Telemetry privacy & secret hygiene:** Never commit hardcoded API keys, tokens, or credentials in client source. In telemetry configuration (e.g., Application Insights `src/appInsights.js`), NEVER enable request/response header tracking or automatic route/URL tracking without explicitly excluding/redacting sensitive headers (`Authorization`, `xi-api-key`, `Ocp-Apim-Subscription-Key`, cookies) and sensitive query/route parameters (auth tokens, access codes, user emails).

---

## 6. Review Discipline (Avoid Noise)

- Report only concrete, verified defects grounded in the diff and base context.
- If a clean refactor or bug fix has no genuine defects, return zero findings — do not invent speculative hypotheticals or style nitpicks.
