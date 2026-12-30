# Packet0 — first-open / pre-owner verification (Lane L)

Date: 2026-12-23. Base: canonical freeze `84258f4a`
(`development-one` = remote `c3ba7a53` + freeze commit).
Worktree `~/workspace/sangam-firstopen`, branch `packet0/firstopen`.
Method: `first_run_software_verification` skill. No push, no ZIP.
No perfect claim — the untested legs below stay untested.

## What was actually run (Linux only)

The app was started the way `start.py` starts it (uvicorn
`backend.main:app` on 127.0.0.1:8001 at `--log-level warning` plus
`scripts/serve_frontend.py` on 5500), with all state redirected to a
fresh isolated scratch dir (database, uploads, workspace, Chroma,
feature flags, HOME). Journeys were walked in Chromium
(Playwright) at 1366×860 and 390×844 (touch), collecting page
errors, console errors, geometry and transfer sizes.

### Fresh data, first open

- Cold start to first `/api/auth/status` 200: **5.58 s**.
  Startup output was one calm line ("Sangam is running — open
  http://127.0.0.1:5500 …") plus FO-2 below.
- Welcome (Namaste, Krishna/Gita artwork, language, Begin) →
  Create account (plain password rule) → first-run setup panel
  (name/language/theme, provider choice, "I'll configure later").
  Zero page errors, zero console errors/warnings.
- Instant chat `10 + 5` answered "10 + 5 = 15. — Instant command,
  no model used." in ~1.0 s (250 ms poll granularity), no model
  connected. See FO-4: the exchange is not persisted.
- Normal chat with no model: plain refusal ("No model connected
  yet… Connect a provider"), typed draft kept in the composer and
  still there after reload. Good.
- Settings reached via profile menu; Settings search "dark mode"
  returns exactly one result (Theme (Paper or Ink) → Design your
  Sangam); "theme", "mic", "phone", "api key" searches all return
  sensible single-place results. Appearance opens Design your
  Sangam. No duplicate editors seen on this path.
- Wrong password: plain "That username or password is not right."
  (one expected 401 in console).
- Desktop: no horizontal overflow (1366 = 1366). Composer is the
  known two-row shape; mic/Speak visible beside Send.

### Warm restart / returning user

- Restart on the same database: **4.86 s** to ready (second warm
  restart 4.53 s); registration correctly closed; login works;
  setup dismissal remembered per browser.
- Warm reload: DOMContentLoaded 0.61 s; 94 resources served from
  cache/service worker (transferSize 0).

### Old-data / settings upgrade path (simulated)

No old-release database fixture exists in the repo, so this leg is
a simulated upgrade, not a real previous-release database: the
fresh database was copied and mutated to a returning user's state —
dark theme, Hindi language, 18px font, compact density, an unknown
legacy settings key, an invalid accent value, an old chat with
messages on a dead provider model — plus a legacy
`localStorage 'sangam-settings'` blob. Restart: **3.58 s** to ready
(OS caches warm). Login applied dark theme + Hindi shell, the old
chat listed under Today, instant chat still answered, zero page or
console errors, no overflow. FO-3 found here.

### Phone width (390×844, touch emulation — not a real phone)

- No horizontal overflow (390 = 390), composer 360×44 visible,
  no visible button under 40px in the sampled set, zero errors.
- FO-1 found here (setup prompt button clipped).
- Composer row is crowded (model picker + attach + knowledge +
  Format + More + mic + send) but usable; recorded, not changed.

### First-load size

Repo gzip-walk method (`_first_load()` in
`tests/test_fix43_speed.py`), re-measured by script on this tree:
**453,013 B gz of the 455,000 B gz budget** (43 files, 35 eager
JS; headroom 1,987 B). Matches CURRENT_STATE. For context, the
actual cold page load transferred 903,723 B on the wire across 60
resources (welcome artwork and API calls included; decoded
1,955,104 B) — the budget metric covers the eager code graph, not
artwork.

### Desktop bundle logic (static only)

- `desktop/Sangam.ico` is a valid multi-size ICO: 836,749 B, 26
  entries, 16–256 px.
- `desktop/Sangam.spec` allowlists config, denylists user-local
  state with Windows-normalised matching, refuses missing/empty
  drivers and a missing backend package in plain words, and
  bundles the icon on every platform.
- Build/install scripts write `desktop-build.log`, fail with plain
  next steps, and include a built-exe smoke check (static read;
  PS5.1 compatibility covered by
  `tests/test_build_desktop_ps51_compat.py`).
- This proves bundle logic only. The Windows GUI leg is untested.

## Defects found and fixed (small, clearly scoped)

- **FO-1 (fixed, live re-verified):** first-run setup
  suggested-prompt button measured 509px wide on a 390px phone
  (right edge 540), clipped by the panel. Root cause:
  `.btn-secondary` is `flex: 0 0 auto` inside the wrapping
  `.setup-personal` row, so the long sentence could not shrink or
  wrap. Fix: `#setupFirstPrompt` gets its own full-width row with
  wrapping text. After: 342px wide, inside the panel (right edge
  366 of 382), height 54 (two lines).
- **FO-2 (fixed, live re-verified):** every startup printed
  `kokoro not installed: No module named 'kokoro'` and the
  faster-whisper twin into the start window. Root cause: missing
  optional components logged at WARNING although the UI already
  explains the state in plain words. Fix: log at INFO (init
  failures stay WARNING). After: startup output is the single
  ready line.
- **FO-3 (fixed, live re-verified):** a legacy
  `localStorage 'sangam-settings'` blob was never removed when
  server settings already existed, so it was re-read on every load
  forever (never applied — server truth won, theme stayed dark).
  Fix: remove the legacy key in that branch. After: blob gone,
  saved theme preserved.

Tests: `tests/test_packet0_firstopen.py` (3 tests, one per fix).
Isolated runner (`scripts/run_isolated_tests.py
--cached-embeddings`, unique scratch): packet0 + first-load budget
**4 passed**; packet0 + auth + welcome + desktop shell + PS5.1
compat + desktop hang + voice **174 passed**, 2 pre-existing
warnings. This is a relevant subset, not the full suite and not a
delivery gate.

## Defects remaining (recorded, not fixed in this lane)

- **FO-4:** instant-command exchanges are in-memory only. Sending
  `10 + 5` shows the exchange, but no chat/message rows are
  created (`chats` stayed 0), the sidebar still says "No
  conversations yet", and a reload loses the exchange — although
  the code comment calls it "a real conversation"
  (`chat.js` FIX33-A path appends DOM nodes and returns without
  persisting). Root cause: the instant path in
  `mainfiles/frontend/js/features/chat/chat.js` never calls the
  chat-create/message-save API. Fixing needs a persistence
  decision (create a chat titled from the command, owner/title/
  model labelling), so it is recorded for the build programme,
  not patched here.
- Cold start is import-bound (~5.6 s cold / ~4.9 s warm on this
  VM; a Windows laptop with antivirus will differ). The launcher
  already waits patiently with plain progress; no change made.
- Phone composer crowding (above) and the known two-row desktop
  composer remain as recorded in CURRENT_STATE.

## Untested legs (honest list)

- Windows `.exe` build, installer, Start Menu/Search, taskbar and
  shortcut icons, WebView2 window behaviour — owner's laptop only.
- Live providers (cloud keys, Ollama with a real model) and
  long-output/Continue behaviour on a real model.
- Hindi (or any) microphone dictation on real hardware; voice
  engines were absent here, which is how FO-2 reproduced.
- Phone QR pairing on a real device; phone checks above are
  Chromium touch emulation at 390×844.
- A real previous-release database/settings upgrade (simulated
  only, above); packaged/frozen artifact first-open (no artifact
  was built in this lane).
- Full test suite / full white-box + black-box delivery gate.
