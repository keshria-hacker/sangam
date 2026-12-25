# PRE-OWNER-GATE R5 §4–§6 — frozen first-open / second launch / browser trap

Run 2026-12-25 ~17:18–17:37 IST, Linux VM x86_64, serial in
this lane. Lane `packet0/gate-r5-frozen` in
`~/workspace/sangam-r5-frozen`, verified clean at candidate
`2302fc8a894d4bbf84cff76d8d8771e7bcba3b34`
(tree `acce7dfb7bd5407cb0fea63128917ef15a623fd4`, dirty 0,
tracked 3,061, test files 1,626, first load
454,502 / 455,000 B gz, secret-shaped 0 in 2,869 files —
`scripts/preowner_gate_check.py` exit 0). Owner fresh approval
2026-12-25 17:17 IST: go ahead in this folder anyway, build/test
the frozen copy on this computer only, local lane commit, no
push/ZIP/merge, owner not asked to test. Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §4–§6; static sections are
in the R5 static lane record (commit `0a2db7f9b`, read via
`git show`). Method: `first_run_software_verification` skill
reread in full before proof. R4 evidence on `67e793b7b` does
not carry over — everything below was rerun on `2302fc8a8`.

**Verdict for §4–§6 on this candidate: PASS on Linux bundle
logic, no genuine failure requiring a code fix, with recorded
minors below and the Windows GUI leg untested.** Frozen Linux
proof is bundle logic only — Windows GUI/WebView2/installer/
Search/taskbar/mic, a real provider, a real local model and a
real phone are **untested** (owner's laptop/phone leg, §11).
Merging this lane makes a new candidate and restarts the gate
at §1. No push, no ZIP, no merge; the owner was not asked to
test.

## Build and artifact

- `desktop/build-desktop.sh` from the exact candidate: exit 0
  in 4m01s (shared-CPU VM), including its own `Sangam --check`
  smoke. Artifact `dist/Sangam` = 366 MB, 1,568 files. Copied
  outside the repo to a clean folder; every launch below ran
  that copy (or a further copy of it) with a clean environment
  (`HOME`/XDG redirected, no `PYTHONPATH`, cwd `/tmp`), so the
  source tree was off the path.
- Bundle audit: `_internal/frontend/{index.html,js/app.js,
  sw.js}`, `_internal/config/providers.yaml`,
  `_internal/Sangam.ico` present; no `.env`, no `SangamData`,
  no database shipped in the fresh bundle.
- Browser trap for the whole run: `BROWSER` and `xdg-open`
  (plus `x-www-browser`, `www-browser`, `sensible-browser`,
  `gnome-open`, `kde-open`, `open`) pointed at logging scripts
  first on `PATH`. **Trap log never created — zero invocations
  across every launch below.**
- Regression set: `tests/test_packet0_frozen_proof.py` isolated
  runner, unique short scratch: **8 passed** in 0.46 s. No
  production code was changed in this lane.

## §4 Fresh data

- GUI launch (no args): this VM has no GTK/Qt window backend,
  so the shell refused in 1.31 s (0.37 s while a backend was
  already running) with one plain message ("Sangam could not
  open its window: this computer has no window backend…
  Your chats and settings were not changed, and Sangam has
  NOT opened in a browser instead"), spawned nothing, touched
  no data. **The real GUI window leg is untested here**;
  journeys below ran headless (Playwright Chromium) against
  the frozen backend re-invoke (`Sangam --sangam-backend`),
  the same backend + frontend the window shows.
- `--check`: exit 0 in 0.63 s, plain launch-plan lines ending
  "Browser will NOT open; Sangam shows in its own window."
- First backend open, fresh data home: ready
  (`/api/auth/status` 200) in **20.61 s**; a second fresh copy
  later in the run took **16.79 s** (its log: `db_ready_ms`
  12,607 fresh vs 246 on the next launch). Startup output was
  exactly one calm line, "Sangam is running in its desktop
  window." No warning flood, no placeholders. The slow
  first-ever open on this shared-CPU VM is a recorded minor
  (below); second launches were 2.94–4.49 s.
- Beginner walk in the browser: welcome (Namaste, Krishna/
  Gita artwork, language list, Begin) → Create account (plain
  password rule: 10+ chars, upper/lower/digit) → setup Step 1
  of 2 (name/language/theme, provider choices, "I'll configure
  later", plain "chat won't answer until a provider is
  connected, but notes, documents and automations already
  work without AI") → chat with honest "No model connected
  yet… Connect a provider" banner. Zero page errors; zero
  console errors on the fresh walk.
- No-model draft: typed message → plain "Connect a model
  first / Your draft is saved…", draft still in the composer
  after reload; cleared on successful send. Suggestion chip
  with a draft present: plain "Your draft was kept — Send or
  clear your draft first, then pick this." Draft never
  silently overwritten.
- Instant commands (no model): `10 + 5` answered
  "10 + 5 = 15. — Instant command, no model used" in 0.79 s
  to visible reply; warm `20 + 7` in 0.76 s. Both persisted
  as chats.
- Local-model leg via a **mock Ollama-protocol server**
  (labelled mock, not a real model; no real local model or
  cloud key exists on this VM; the shell-created `.env`
  master key was emulated for the bare backend re-invoke):
  model discovered as `gate-mock:1b`, chip shows it. First
  mock reply complete in ~3.3 s (mock streams a chunk every
  0.12 s after 0.3 s thinking, so this bounds Sangam's
  overhead, not a real model's speed); distinct-word replies:
  first visible 0.60 s / complete 0.82 s, warm first visible
  0.68 s / complete 0.96 s. Output painted incrementally.
  Thinking showed real steps mid-task ("Thinking",
  "Connecting…", "Writing the reply…", then "Thought for
  0.4–2.5 s"); expanding it mid-task did not break the stream.
  After a reload the label shows only the duration (e.g.
  "0.8 s") — recorded minor.
- Long output + Continue (mock, twice): 30 numbered lines
  ended with `done_reason=length`; the app said "Reply hit
  the length limit — continuing it for you", auto-continued,
  and finished lines 31–40 + "Program complete" with no
  repetition or corruption. Real-model long output stays
  untested (no real model here).
- Main journeys walked in the UI: chat; Documents (templates,
  "No AI needed", export formats named); Automations list
  ("works without AI", plain empty states); Image entry
  ("No image engine connected — generation needs one
  (Settings), but 'Edit a photo' below works without AI");
  Knowledge › Files (upload/search entry, "No uploaded
  files"); Overview (recent activity, honest cards); profile
  menu (Privacy & data, Settings, Usage, shortcuts, Sign
  out); visible Dictate (mic) button beside Send — mic itself
  untested. Research: job created via API (201, planned with
  4 plan steps, no model needed to plan); a full research run
  needs a model/search provider — untested live.
- API journeys on the frozen backend: chats, automations,
  user settings, providers, models, research jobs all 200;
  code-run `print(6*7)` → `42` (sandbox engine, ~1.1 s);
  document summarize without a model returned an extractive
  summary (200); image generate with no engine → plain 503
  "No image engine available… nothing was made"; TTS with no
  engine → plain 503 likewise.
- Dependency states: no provider (plain refusal, draft kept,
  above); dead/unauthorised provider (fake OpenAI key saved
  masked, key test `success:false, key_invalid:true`,
  count 0 in 0.52 s; UI banner "OpenAI is unreachable right
  now. Local Ollama chat still works.", chip stayed on the
  local mock — never claimed connected); local reachable
  (mock, above). The "openai 0/1000" quota chip still shows
  beside a dead provider — recorded minor, carried from R4.
- Settings search: "dark mode" → exactly 1 match,
  "Theme (Paper or Ink) … in Design your Sangam". One obvious
  place on this path.
- Phone width 390×844 (Chromium touch emulation, not a real
  phone): welcome → Begin → sign-in → chat walked; no
  horizontal overflow (390 = 390), composer 360×44 visible,
  0 of 35 visible buttons under 40 px tall. First load
  58 resources / 1,681,794 B decoded / 625,502 B transfer;
  warm reload 58 resources / 1,354,577 B decoded /
  17,486 B transfer (service-worker cache; first-load gzip
  budget is §1's 454,502 / 455,000 B gz). Real-phone
  pairing/quality untested.

## §4 Old data (upgrade)

- Previous-release home seeded with the R3-era candidate
  `db0cbb886` source backend (account, mock-model chat, dark
  theme, 18 px font, Hindi language, enabled daily
  automations, stale cache file), then opened by a frozen
  candidate copy (data home + matching `.env` pair): ready in
  4.48 s, one calm line, login 200, old chat listed (200),
  automations listed (200, `enabled:true` with truthful
  `scheduler_enabled:false / effectively_enabled:false`),
  settings preserved exactly (theme dark, fontSize 18,
  language hi). UI under the saved preferences: Hindi shell,
  dark theme applied, old chat in history, zero page errors.
- Restored-database quarantine: proved in the R5 static lane
  §10 rerun on this candidate (commit `0a2db7f9b`) — cited,
  not redone here.
- Split-brain: both `SangamData/history/sangam.db` and
  `mainfiles/history/sangam.db` populated → candidate opened
  the SangamData copy (ready 3.54 s), printed the plain
  split-brain warning, and wrote
  `SangamData/history/DATA_HOME_NOTICE.txt`. Nothing merged.
- Service worker: registered, active and controlling at
  runtime; static check confirms the shell-version handshake
  with reload banner (no auto-reload, typed prompt safe) and
  the boot watchdog in `index.html` ("Sangam did not finish
  loading" + Reload). A real old-frontend/new-backend update
  cycle is a live leg, untested here.

## §5 Second launch

- Close + relaunch (repeatedly): ready 2.94–4.49 s each time,
  login/session and chats intact (5 chats after the update
  simulation below), draft preserved across launches.
- Launch while running: GUI launch refused plainly (no-GUI
  preflight, 0.37 s) and spawned no second backend; a second
  frozen backend re-invoke on the same busy port refused
  plainly in 0.31 s, exit 1 ("port … is already used by
  another application… Sangam has NOT opened in a browser
  instead") — the R4 busy-port hang fix holds on this
  candidate. The real second-window attach behaviour needs
  the GUI — untested here.
- Killed process: backend `kill -9`, relaunch ready in
  3.04 s, data intact, log present at
  `SangamData/logs/app.log`.
- Backend-fail path: corrupt database file → exit 3 in
  3.84 s with the plain sentence "Sangam's database file is
  damaged or is not a database. Nothing was changed. Restore
  it from a backup, or move the file aside…" — but preceded
  in the backend log by a full Python traceback (recorded
  minor, carried from R4; the shell splash/log-path leg is
  GUI, untested here). No browser opened.
- Rebuild preserves data: marker file in
  `dist/Sangam/SangamData` and `dist/Sangam/.env` planted,
  full rebuild (2m16s, exit 0) restored both untouched.
- Update/uninstall preserve data (Linux simulation of the
  installer contract): program files replaced keeping
  `SangamData` + `.env` (database SHA-256 unchanged,
  `3d387c4e…` before and after), relaunch ready 3.89 s,
  login 200, chats 200. Real Windows installer/uninstaller/
  Search/taskbar untested.

## §6 Browser must not open

- Trap (`BROWSER`/`xdg-open`/friends logging) recorded
  **zero invocations** (log file never created) across: fresh
  GUI launch, `--check`, fresh backend first open, all
  browser-UI journeys (the harness's own Chromium is the test
  driver, not Sangam opening a browser), second launch,
  launch-while-running, busy-port refusal, corrupt-DB
  failure, killed-process recovery, split-brain launch,
  old-data open, phone-width walk, and update/uninstall
  simulation.
- External links (static): the only `webbrowser.open` in the
  shell is the user-click external-link opener;
  `OPEN_EXTERNAL_LINKS_IN_BROWSER=False`. A real click-through
  in the desktop window is a GUI leg, untested here.
- `start.bat`/`start.py` remain the separate, labelled
  source/browser path ("Starts Sangam and opens it in your
  browser"); the desktop shortcut path never runs them
  (static check; Windows shortcut leg untested).

## Recorded minors (not fixed here)

- First-ever frozen open is slow on this VM: 20.61 s and
  16.79 s fresh (database creation dominates:
  `db_ready_ms` 12,607 fresh vs 246 warm) vs 2.94–4.49 s
  second launches. No gate threshold exists for this; the
  splash/watchdog experience of that wait is a GUI leg,
  untested here. Weak-laptop cold start stays an honest
  residual.
- Corrupt-DB startup prints a full traceback before the plain
  sentence in the backend log (above; carried from R4).
- Fetching `/openapi.json` logs a `UserWarning: Duplicate
  Operation ID health_check_health_get` in the backend log.
  User-facing state unaffected.
- "openai 0/1000" quota chip shows in the composer beside a
  dead provider — confusing but not false (carried from R4).
- Thinking label after reload shows only the duration
  ("0.8 s"), not the steps shown mid-task.

## Untested legs (named)

Windows GUI window/WebView2, installer, Start Menu/Search,
taskbar/shortcut icons, real mic/dictation, real cloud
provider reply, real local model (mock protocol only),
real-model long output, full research run, real phone
pairing/quality, real SW update cycle, second-window attach,
external-link click-through in the desktop window. §8 full
suite and §11 owner Windows proof are outside this lane and
still owed; gate R5 as a whole is **not passed**.
