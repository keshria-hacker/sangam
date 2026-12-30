# PRE-OWNER-GATE R4 §4–§6 — frozen first-open / second launch / browser trap

Run 2026-12-25 ~03:15–03:40 IST, Linux VM x86_64, serial and
quiet (no parallel shards). Lane `packet0/gate-r4-frozen` in
`~/workspace/sangam-frozen2`, created clean from candidate
`development-one@67e793b7bee28f369d557f4faa5c265dd365e52e`
(tree `5b16d189f2b5b4df5d0782117d3545907fe3dfe3`;
`development@9a6d51060`, 4,209 commits, tree-equal per parent
stamp). Checklist: [PREOWNER_GATE.md](PREOWNER_GATE.md) §4–§6.
Method: `first_run_software_verification` skill (read in full
first), plus AGENTS.md / PREOWNER_GATE §4–§6 / CURRENT_STATE.md.

**Verdict for §4–§6 on this candidate: PASS on Linux bundle
logic, with one genuine defect found and fixed in-lane (below)
and the Windows GUI leg untested.** This is defect-finding
evidence on `67e793b7b`; merging this lane (or the §10 lane)
makes a new candidate and restarts the gate at §1, so §4–§6
must be rerun on the merged candidate. No push, no ZIP, no
merge; the owner was not asked to test. Frozen Linux proof is
bundle logic only — Windows GUI/WebView2/installer/Search/
taskbar/mic are **untested** (owner's laptop leg, §11).

## Build and artifact

- `desktop/build-desktop.sh` from the candidate: exit 0 in
  2m10s, including its own `Sangam --check` smoke. Artifact
  `dist/Sangam` = 366 MB, 1,568 files at copy time (1,575
  after first runs created data). Copied outside the repo to
  a clean folder; every launch below ran that copy with a
  clean environment (`HOME`/XDG redirected, no `PYTHONPATH`,
  cwd `/tmp`), so the source tree was off the path.
- Bundle audit: `_internal/frontend/{index.html,js/app.js,
  sw.js}`, `_internal/config/providers.yaml`,
  `_internal/Sangam.ico`, backend package present;
  `_internal/history` empty (no database shipped); no `.env`
  or owner data in the fresh bundle.
- Browser trap for the whole run: `BROWSER` and `xdg-open`
  (plus `x-www-browser`, `www-browser`, `sensible-browser`,
  `gnome-open`, `kde-open`, `open`) pointed at logging
  scripts first on `PATH`. **Trap log never created — zero
  invocations across every launch below.**

## §4 Fresh data

- GUI launch (no args): this VM has no GTK/Qt window backend,
  so the shell refused in 0.32 s with one plain message
  ("Sangam could not open its window: this computer has no
  window backend… Your chats and settings were not changed,
  and Sangam has NOT opened in a browser instead"), spawned
  nothing, touched no data. **The real GUI window leg is
  untested here**; journeys below ran headless (Playwright
  Chromium) against the frozen backend re-invoke
  (`Sangam --sangam-backend`), which is the same backend +
  frontend the window shows.
- `--check`: exit 0 in 0.28 s, plain launch-plan lines ending
  "Browser will NOT open; Sangam shows in its own window."
- First backend open, fresh data home: ready
  (`/api/auth/status` 200) in **3.31 s**; startup output was
  exactly one calm line, "Sangam is running in its desktop
  window." No warning flood, no placeholders.
- Beginner walk in the browser: welcome (Namaste, Krishna/
  Gita artwork, language list, Begin) → Create account
  (plain password rule) → setup Step 1 of 2 (name/language/
  theme, provider choices, "I'll configure later", plain
  "chat won't answer until a provider is connected, but
  notes, documents and automations already work without AI")
  → chat with honest "No model connected yet… Connect a
  provider" banner. Zero page errors; zero console errors
  on the fresh walk.
- Cold/warm replies (no model connected): instant command
  `10 + 5` answered "10 + 5 = 15. — Instant command, no
  model used" and persisted as a chat. First send of a later
  launch 1.23 s to visible reply, warm 1.81 s (100 ms poll
  granularity; instant path, not a model).
- Local-model leg via a **mock Ollama-protocol server**
  (labelled mock, not a real model; no real local model or
  cloud key exists on this VM): model discovered as
  `ollama::ollama/gate-mock:1b`, chip shows it. Cold first
  visible words **2.11 s**, complete 3.17 s; warm first
  visible **0.84 s**, complete 1.87 s (mock streams a word
  every 0.25 s, so these bound Sangam's overhead, not a real
  model's speed). Output painted incrementally. Thinking
  showed real steps with timestamps ("Connecting to
  gate-mock:1b on this computer… +0.0s / Connected… +1.5s /
  Asking… / The model is reasoning — its real reasoning is
  below… / Writing the reply…") and the mock's reasoning
  text. Fallback honesty in the same reply: "OpenAI is
  unreachable right now. Local Ollama chat still works."
- Long output + Continue (mock): 30-line program ended with
  `done_reason=length`; the app said "Reply hit the length
  limit — continuing it for you", auto-continued with an
  explicit "Continue the previous response… Do not repeat"
  request, and finished lines 31–40 + "Program complete"
  with no repetition or corruption. Real-model long output
  stays untested (no real model here).
- Main journeys walked in the UI: chat; Documents (templates,
  "No AI needed", export formats named); Automations list
  ("works without AI", empty states plain); Image entry
  ("No image engine connected — generation needs one
  (Settings), but 'Edit a photo' below works without AI");
  Create › Voice (read-aloud + record/transcribe entry,
  mic itself untested); Work › Code (code agent + write/run
  yourself, plain not-sandboxed warning); Knowledge › Files
  (upload/search entry, "No uploaded files"); Overview
  (honest no-model card); profile menu (Privacy & data,
  Settings, Usage, shortcuts, Sign out). Research: job
  created via API (201, planned with 4 plan steps, template
  planner, no model needed to plan); a full research run
  needs a model/search provider — untested live.
- API journeys on the frozen backend: chats list, automations
  list, profile, user settings, providers, models all 200;
  code-run `print(6*7)` → `42` in 0.41 s (sandbox engine),
  5,000-char output also 200; document summarize without a
  model returned an extractive summary; image generate with
  no engine → plain 503 "No image engine available… nothing
  was made"; TTS with no engine → plain 503 likewise.
- Dependency states: no provider (plain refusal, draft kept,
  below); dead/unauthorised provider (fake OpenAI key saved
  masked, key test `success:false, key_invalid:true` in
  0.88 s, models `[]`, UI stayed "No model yet" +
  "Connect a model first" — never claimed connected);
  local unreachable (Ollama/LM Studio/llama.cpp/vLLM/Jan all
  reported `unreachable` with plain start hints); local
  reachable (mock, above). Note: saving a provider key
  requires the shell-created `.env` master key; a bare
  backend re-invoke without it refuses plainly ("secret-
  keeping key is not set up yet… Restart Sangam from its
  normal launcher… Nothing was saved") — correct behaviour,
  harness emulated the shell `.env` after that.
- Settings search: "dark mode" → exactly one result row,
  "Theme (Paper or Ink) … in Design your Sangam"; "mic" →
  Voice. One obvious place each on this path.
- Suggestion chip with a draft present: plain "Your draft
  was kept — Send or clear your draft first, then pick
  this." Draft never silently overwritten.
- Draft: typed message with no model → plain "Connect a
  model first / Your draft is saved…", draft still in the
  composer after reload and after a full backend relaunch;
  cleared on successful send (instant and mock-model sends
  both left the composer empty).
- Phone width 390×844 (Chromium touch emulation, not a real
  phone): no horizontal overflow (390 = 390), composer
  360×44 visible, 0 visible buttons under 40 px tall in the
  sampled set. First load 91 resources / 2,271,376 B decoded
  body sum; warm reload 96 resources / 2,094,524 B decoded
  (decoded sums, not wire bytes — service-worker cache does
  not reduce decoded size; first-load gzip budget is §1's
  454,502 / 455,000 B gz). Real-phone pairing/quality
  untested.

## §4 Old data (upgrade)

- Previous-release home seeded with the R3-era candidate
  `db0cbb886` source backend (account, chat, dark theme,
  18 px font, Hindi language, dead old default model,
  enabled daily automation, stale cache file), then opened
  by the frozen candidate copy (data home + matching `.env`
  pair): ready in 3.27 s, one calm line, login 200, old
  chats listed (200), automations listed (200, old automation
  present; `enabled:true` with truthful
  `scheduler_enabled:false / effectively_enabled:false`),
  settings preserved exactly (theme dark, fontSize 18,
  language hi, default model unchanged). History/list
  screens open on upgraded data.
- Restored-database quarantine: already proved in §10
  (`packet0/gate-r4`, commit `155914c2b`, incl. the
  first-session backup-identity fix) — cited, not redone.
- Split-brain: both `SangamData/history/sangam.db` and
  `mainfiles/history/sangam.db` populated → candidate opened
  the SangamData copy and wrote a plain
  `DATA_HOME_NOTICE.txt`: "Sangam data exists in BOTH folders
  (SangamData and mainfiles)… The other folder was not
  changed or merged — chats saved there will not appear
  here." Nothing merged. (First attempt copied the sibling
  DB without its `-wal`, so it read as empty and no warning
  fired — harness error, corrected; with the WAL present
  the warning fired as designed.)
- Service worker: registered and controlling at runtime,
  shell version `20261223a` reported by the handshake;
  static check confirms version-mismatch reload banner
  (no auto-reload, typed prompt safe) and the boot watchdog
  in `index.html` (plain "Sangam did not finish loading" +
  Reload after 20 s / on boot error, stood down by app.js).
  A real old-frontend/new-backend update cycle is a live leg,
  untested here.

## §5 Second launch

- Close + relaunch (repeatedly): ready 2.80–3.81 s each time,
  registration correctly closed, login/session and chats
  intact, draft preserved across launches.
- Launch while running: GUI launch refused plainly (no-GUI
  preflight, 0.35 s) and spawned no second backend;
  `--check` while the preferred port was held by a dummy
  listener said plainly it would use a different port
  (52269) and changed nothing. The real second-window attach
  behaviour needs the GUI — untested here.
- **Defect found:** a second frozen backend re-invoke on the
  same busy port printed "Sangam is running in its desktop
  window", logged the uvicorn bind error, then **hung**
  (still running after 20 s and after 30 s in two probes)
  instead of exiting — the shell supervisor could not tell
  it had failed. Root cause: lifespan prints the running
  line before uvicorn binds, and the failed-bind process
  never exits. Reachable via the port pick→bind race or a
  manual backend re-invoke; the shell normally picks a free
  port and second launches attach.
  **Fix (in-lane, small):** `run_backend_mode` probes the
  bind before importing the app and refuses plainly
  ("port … is already used by another application… Sangam
  has NOT opened in a browser instead"), exit 1.
  Regression test
  `tests/test_packet0_frozen_proof.py::test_backend_mode_busy_port_refuses_plainly`;
  isolated runner, unique scratch: **8 passed** (whole file).
  Rebuilt frozen and re-proved: busy-port re-invoke now
  exits 1 in 0.32 s with the plain message, trap silent.
  Merging this fix makes a new candidate and restarts the
  gate at §1.
- Killed process: backend `kill -9`, relaunch ready in
  3.53 s, data intact, log present at
  `SangamData/logs/app.log`.
- Backend-fail path: corrupt database file → exit 3 in
  3.24 s with the plain sentence "Sangam's database file is
  damaged or is not a database. Nothing was changed. Restore
  it from a backup, or move the file aside…" — but preceded
  in the backend log by a full Python traceback. The plain
  sentence is right; the traceback flood in the log is a
  recorded minor (the shell splash/log-path leg is GUI,
  untested here). No browser opened.
- Rebuild preserves data: marker file in
  `dist/Sangam/SangamData` and `dist/Sangam/.env` planted,
  full rebuild (2m12s, exit 0) restored both untouched.
- Update/uninstall preserve data (Linux simulation of the
  installer contract): program files removed keeping
  `SangamData` + `.env` (database SHA-256 unchanged),
  program copied back over (hash still unchanged), relaunch
  ready 4.29 s with data intact. Real Windows
  installer/uninstaller/Search/taskbar untested.

## §6 Browser must not open

- Trap (`BROWSER`/`xdg-open`/friends logging) recorded
  **zero invocations** across: fresh GUI launch, `--check`,
  fresh backend first open, all browser-UI journeys (the
  harness's own Chromium is the test driver, not Sangam
  opening a browser), second launch, launch-while-running,
  port-busy `--check`, corrupt-DB failure, killed-process
  recovery, split-brain launch, update/uninstall simulation,
  and the busy-port defect probes before and after the fix.
- External links (static): the only `webbrowser.open` in the
  shell is `WindowBridge.open_external`, user-click only,
  http/https only, refuses Sangam's own origin incl. loopback
  spellings; `OPEN_EXTERNAL_LINKS_IN_BROWSER=False`;
  frontend external anchors carry `target="_blank"
  rel="noopener noreferrer"` with visible host / "(opens in
  new tab)" notes. A real click-through in the desktop
  window is a GUI leg, untested here.
- `start.bat`/`start.py` remain the separate, labelled
  source/browser path ("Starts Sangam and opens it in your
  browser"); the desktop shortcut path never runs them
  (static check; Windows shortcut leg untested).

## Recorded minors (not fixed here)

- Backend log repeats "Model discovery for openai failed
  after collecting 0 models (HTTPStatusError)" once per
  models refresh with a dead key (7× in one session) — log
  noise, user-facing state stayed honest.
- Corrupt-DB startup prints a full traceback before the
  plain sentence in the backend log (above).
- "openai 0/1000" quota chip shows in the composer even with
  no working model — confusing but not false.

## Untested legs (named)

Windows GUI window/WebView2, installer, Start Menu/Search,
taskbar/shortcut icons, real mic/dictation, real cloud
provider reply, real local model (mock protocol only),
real-model long output, full research run, real phone
pairing/quality, real SW update cycle, second-window attach,
external-link click-through in the desktop window. §8 full
suite and §11 owner Windows proof are outside this lane and
still owed; gate R4 as a whole is **not passed**.
