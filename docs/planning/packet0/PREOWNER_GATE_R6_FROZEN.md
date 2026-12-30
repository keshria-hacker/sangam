# PRE-OWNER-GATE R6 §4–§6 — frozen + usability/cosmetic/e2e

Run 2026-12-25 ~18:51–19:20 IST, Linux VM x86_64, serial in
this lane. Lane `packet0/gate-r6-frozen2` in
`~/workspace/sangam-r5-frozen`, verified clean at candidate
`d25def2c18a65d5779d41a0328980efc90855b0d`
(tree `e218b807ee95dda0746f0e386c0076bfbc69628f`, dirty 0,
tracked 3,069, test files 1,626, first load
454,502 / 455,000 B gz, secret-shaped 0 in 2,877 files —
`scripts/preowner_gate_check.py` exit 0, matching the R6
static lane). Owner approved frozen work 2026-12-25
14:22/17:17 IST; local only, no push/ZIP/merge, owner not
asked to test, no check cut. Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §4–§6 plus the
usability/cosmetic/customer-e2e gaps owed from R5/R6-static.
Method: `first_run_software_verification` skill reread in
full first. R5 evidence on `2302fc8a8` is history only —
everything below was rerun on `d25def2c1` (docs-only delta
from R5; frontend/`desktop/` byte-identical, per R6 static).
Parallel §8 shard lanes shared this VM, so timings carry
their 1-minute load average; the lane itself ran serially.

**Verdict for §4–§6 on this candidate: PASS on Linux bundle
logic, no genuine failure requiring a code fix, with the
recorded minors below and the Windows GUI leg untested.**
Usability/cosmetic/e2e: walked and closed as recorded
below — document e2e passes, workflow-run and Settings
search findings stand as minors, not hidden. Frozen Linux
proof is bundle logic only — Windows GUI/WebView2/
installer/Search/taskbar/mic, a real provider, a real
local model and a real phone are **untested** (owner's
laptop/phone leg, §11). Merging this lane makes a new
candidate and restarts the gate at §1. No push, no ZIP,
no merge; the owner was not asked to test.

## Build and artifact

- `desktop/build-desktop.sh` from the exact candidate:
  exit 0 in 5m50s (shared-CPU VM, parallel shards), including
  its own `Sangam --check` smoke. Artifact `dist/Sangam`
  = 366 MB, 1,570 files. The R5 rebuild-preserve marker in
  `dist/Sangam/SangamData` survived this rebuild untouched
  (rebuild-preserves-data evidence). Copies were run
  outside the repo (`~/workspace/r6f2/app*`) with clean
  environment (`HOME`/XDG redirected, no `PYTHONPATH`,
  cwd `/tmp`), source tree off the path.
- Bundle audit: `_internal/frontend/{index.html,js/app.js,
  sw.js}`, `_internal/config/providers.yaml`,
  `_internal/Sangam.ico` present; after removing the
  preserved marker home, no `.env`, `SangamData` or
  database in the fresh copy.
- Browser trap for the whole run: `BROWSER` and `xdg-open`
  (plus `x-www-browser`, `www-browser`, `sensible-browser`,
  `gnome-open`, `kde-open`, `open`) pointed at logging
  scripts first on `PATH`. **Trap log never created — zero
  invocations across every launch below.**
- Regression set: `tests/test_packet0_frozen_proof.py`
  isolated runner, unique scratch: **8 passed** in 0.97 s.
  No production code was changed in this lane.
- Harness note, honestly: the first copy was placed under
  `/tmp` (512 MB tmpfs here) and filled it; that run's
  document-save failure was ENOSPC-caused and is **not**
  counted. The clean rerun from `~/workspace/r6f2` below
  is the evidence. A first-use Chroma embedding download
  (~79 MB) also flooded the backend log with progress
  lines in that contaminated run — recorded minor.

## §4 Fresh data

- GUI launch (no args): no GTK/Qt backend on this VM, so
  the shell refused in 0.91 s with one plain message
  ("Sangam could not open its window… Your chats and
  settings were not changed, and Sangam has NOT opened in
  a browser instead"), spawned nothing. `--check`: exit 0
  in 0.68 s, ending "Browser will NOT open; Sangam shows
  in its own window." **Real GUI window leg untested**;
  journeys ran headless (Playwright Chromium) against the
  frozen backend re-invoke (`Sangam --sangam-backend`),
  the same backend + frontend the window shows.
- First backend open, fresh data home: ready
  (`/api/auth/status` 200) in **8.20 s** at load 5.45;
  a second fresh copy later took **47.59 s** at load 5.61
  (parallel-shard contention + first-use embedding
  download; variance is the honest number here, not a
  quiet-machine claim). Startup output was exactly one
  calm line, "Sangam is running in its desktop window."
- Beginner walk: welcome (Namaste, Krishna/Gita artwork,
  language list, Begin) → Create account → setup Step 1
  of 2 (name/language/theme, "Look around first" +
  skip link, plain no-model wording) → chat with honest
  "No model connected yet. Try “open calendar” or
  “10 + 5”… Notes, documents and automations work
  without AI" banner. Zero page errors throughout.
- Instant command (no model): `10 + 5` → "10 + 5 = 15.
  — Instant command, no model used" in 2.62 s to visible
  reply under load; composer cleared on success.
- No-model draft: typed message → plain "Connect a model
  first / Your draft is saved…", draft still in the
  composer after reload. Draft never lost.
- Local-model leg via a **mock Ollama-protocol server**
  (labelled mock, not a real model; no real local model
  or cloud key on this VM; shell-created `.env` master
  key emulated in Fernet format for the bare backend
  re-invoke): model discovered as `gate-mock:1b`, chip
  shows it. Cold reply first visible **1.12 s** /
  complete 2.00 s; warm first visible **1.09 s** /
  complete 1.89 s (mock streams after 0.3 s thinking, so
  this bounds Sangam's overhead, not a real model).
  Output painted incrementally. Thinking showed real
  steps mid-task ("Thinking…", "Connecting to
  gate-mock:1b on this computer…", "Connected…",
  "Asking…", "Writing the reply…", then "Thought for
  0.5–0.6 s").
- Long output + Continue (mock): 30 numbered lines ended
  `done_reason=length`; the app auto-continued and
  finished lines 31–40 + "Program complete" in 4.59 s,
  no repetition or corruption. Real-model long output
  untested.
- Customer e2e (`tests/e2e/no_model_journey.py` journeys
  against the frozen backend, harness copy with a known
  password): chat/settings path walked manually above;
  **document journey passed** (create → edit → Version 2
  → Word export → versions → reload → reopen) in
  29.9 s, then 7.8 s on repeat; **workflow journey
  partially**: template created, edited to Version 2,
  loop-edge save refused plainly — but Run was refused
  with "'Greet and shout' is switched off, so it did not
  run. Switch it on first…" where the journey expects a
  completed run. That refusal is safety-correct (AI/
  template automations never auto-activate) and plainly
  worded with the next step; the journey expectation is
  stale and a Run button offered while off is a usability
  minor. Recorded, not fixed here.
- API journeys on the frozen backend: chats, automations,
  user settings, providers, models, research jobs all
  200; code-run `print(6*7)` → `42` (sandbox, 2.5 s);
  image generate with no engine → plain 503 "No image
  engine available… nothing was made"; TTS likewise 503.
- Dependency states: no provider (plain refusal, draft
  kept, above); dead/unauthorised provider (fake OpenAI
  key saved masked `sk-fak···real`, key test
  `success:false, key_invalid:true`, count 0 in 3.0 s;
  providers list still only Ollama — never claimed
  connected); local reachable (mock, above).
- Settings search (beginner task): "dark mode" → exactly
  1 match, "Theme (Paper or Ink) … in Design your
  Sangam". "api key" → many provider keys under Provider
  API keys (plus Security, per R5 static); "budget" →
  Budgets + "Telling you things". KF-R5-4 stands.
- Cosmetic (desktop 1366×860): no horizontal overflow
  (1366 = 1366), composer 762×36, 21 visible buttons in
  chat, 0 under 32 px tall, visible Dictate (mic) button
  ("Dictate message") — mic itself untested; paper
  background `rgb(243,237,224)`, Inter. Suggestion chips
  read in the user's voice ("Help me choose the right AI
  model", "Help me write some code", …). Sidebar: New
  chat + Search + profile on the chat surface. This is a
  geometry/overflow probe, not a premium-design claim
  against a reference.
- Phone width 390×844 (Chromium touch emulation, not a
  real phone): welcome → Begin → sign-in → chat walked;
  no horizontal overflow (390 = 390), composer 360×44,
  0 of 37 visible buttons under 40 px tall. First load
  97 resources / 2,079,152 B decoded / 638,464 B transfer;
  warm reload 94 resources / 2,035,901 B decoded /
  6,778 B transfer (service worker controlling). Real-
  phone pairing/quality untested.

## §4 Old data (upgrade)

- Data home from the fresh walk, preferences set to dark
  theme / 18 px font / Hindi, stale cache file planted,
  then opened by a fresh frozen program copy (data home +
  matching `.env` pair — also the update-preserves-data
  simulation): ready in 8.19 s at load 0.88, one calm
  line, login 200, chats listed (200, history intact),
  automations 200, settings preserved exactly (dark/18/
  hi). UI under saved preferences: Hindi shell, dark
  background `rgb(28,26,23)`, old chats in history, zero
  page errors.
- Split-brain: both `SangamData/history/sangam.db` and
  `mainfiles/history/sangam.db` populated (identical
  copy) → chosen home opened (5.10 s / 6.99 s), nothing
  merged — but **no `DATA_HOME_NOTICE.txt` or warning
  line was observed** in this identical-identity setup,
  unlike R5's different-database seed. Sub-leg recorded
  as not re-proved here, not claimed.
- Service worker: registered and controlling at runtime
  (phone warm reload above). A real old-frontend/new-
  backend update cycle is a live leg, untested here.
  Restored-database quarantine is the §10 lane's proof,
  cited not redone.

## §5 Second launch

- Close + relaunch: ready **6.38 s** at load 0.52
  (quietest timing leg), data/session intact; earlier
  relaunches 7.26–12.19 s under shard load.
- Launch while running: GUI launch refused plainly
  (no-GUI preflight, 0.78 s), no second backend; second
  frozen backend on the busy port refused plainly in
  0.74 s, exit 1 ("port … is already used by another
  application… Sangam has NOT opened in a browser
  instead") — the R4 busy-port hang fix holds.
- Same-port relaunch immediately after close was refused
  with the same busy-port message while the old sockets
  were in TIME_WAIT (the probe binds without
  `SO_REUSEADDR`); it cleared within ~1–2 minutes and a
  different port worked at once. The desktop shell picks
  a free port, so the owner window is not trapped; the
  bare backend re-invoke is. Recorded minor.
- Killed process: backend `kill -9`, relaunch ready in
  7.27 s at load 0.48, data intact, log at
  `SangamData/logs/app.log`.
- Backend-fail path: corrupt database → exit 3 in 9.09 s
  with the plain sentence "Sangam's database file is
  damaged or is not a database. Nothing was changed.
  Restore it from a backup, or move the file aside…" —
  preceded in the backend log by a full Python traceback
  (recorded minor, carried from R4/R5). No browser opened.
- Rebuild/update preserve data: R5 marker survived the
  R6 rebuild (above); fresh program copy over the old
  data home preserved everything (§4 old data). Real
  Windows installer/uninstaller/Search/taskbar untested.

## §6 Browser must not open

- Trap recorded **zero invocations** (log file never
  created) across: GUI launch, `--check`, fresh first
  open, all UI journeys (the harness's own Chromium is
  the test driver, not Sangam opening a browser), second
  launch, launch-while-running, busy-port and TIME_WAIT
  refusals, corrupt-DB failure, killed-process recovery,
  split-brain launch, old-data open, phone-width walk.
- External links (static): `OPEN_EXTERNAL_LINKS_IN_
  BROWSER=False` in the shell; a real click-through in
  the desktop window is a GUI leg, untested here.
- `start.bat`/`start.py` remain the separate, labelled
  source/browser path; the desktop shortcut never runs
  them (static; Windows shortcut leg untested).

## Recorded minors (not fixed here)

- Fresh-open timing variance under parallel load:
  8.20 s and 47.59 s fresh vs 6.38 s quiet second launch.
  No gate threshold exists; weak-laptop cold start stays
  an honest residual, and the splash experience of the
  wait is a GUI leg, untested here.
- First-use Chroma embedding download (~79 MB) floods the
  backend log with progress lines (contaminated run).
- Same-port bare-backend relaunch refused during
  TIME_WAIT (above); shell port-picking avoids it.
- Corrupt-DB traceback before the plain sentence (above).
- Workflow Run offered while switched off; refusal is
  plain and safety-correct, journey expectation stale.
- Settings search: "api key"/"budget" return more than
  one section (KF-R5-4 stands); LAN second-editor finding
  from R5 static not re-walked in GUI here.
- Split-brain warning not observed with an identical DB
  copy (above) — needs a different-database seed to
  re-prove, as R5 had.

## Untested legs (named)

Windows GUI window/WebView2, installer, Start Menu/
Search, taskbar/shortcut icons, real mic/dictation, real
cloud provider reply, real local model (mock protocol
only), real-model long output, full research run, real
phone pairing/quality, real SW update cycle, second-
window attach, external-link click-through in the
desktop window. §8 full suite and §11 owner Windows
proof are outside this lane and still owed; gate R6 as a
whole is **not passed**.
