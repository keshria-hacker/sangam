# FIX10-E2E — submission-grade demo path, customer E2E round 10

Round 10 batch. Phases stopped, no new features, no push.
Base `c4c26455` (fix round 9 final). Branch `fix10-e2e`,
worktree `~/workspace/sangam-fix10-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points), `docs/planning/requirements/REQ-A…REQ-L`,
`FEATURE_TRACEABILITY.json` (**733: 729 Implemented / 4 Partially /
0 Not**; SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
FIX7 J01–J34, FIX8 C01–C35 and FIX9 E01–E39 are not repeated; this
round walks the exact submission demo path in presenter order and
verifies the demo content *inside* the exported files.

Probe: `tests/e2e/probe_fix10_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider Jarvis leg, and the real
local mini model `qwen2.5:0.5b` (Ollama, `~/workspace/local-models`,
port 11499) through Sangam's chat stream. A plain-words refusal
counts as PASS only where the requirement itself is honesty (no
engine/key/model); core no-AI work must work.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| D01 docs consistency | Traceability 733=729/4/0 with the 4 Partials named, EPICS 19/90/761, REQ-A..L present, start scripts + README exist | PASS |
| D02 cold start | Healthy, one banner, no warning flood | PASS (5.4 s here) |
| D03 welcome→account→chat | Namaste welcome, create account, land in composer | PASS |
| D04 draft survives reload | Typed unsent prompt returns to the composer after reload, session intact | PASS |
| D05 no-model chat | Plain "No model yet" words, typed prompt preserved (never lost), no page errors | PASS |
| D06 logout/login | Logout revokes (204→401), wrong password plain 401, login back works | PASS |
| D07 office exports | Doc/sheet/slides created no-AI; marker verified **inside** docx/xlsx/pptx (unzipped XML), PDF + HTML + CSV + MD carry it | PASS |
| D08 poster/diagram | SVG exports carry the demo text | PASS |
| D09 life + search | Calendar event, goal, note created; knowledge search finds the demo memory | PASS |
| D10 everyday tools | Calculator exact (1250*4+500=5500); instant no-model commands answer | PASS |
| D11 automation | Created paused, runs on demand, run history kept | PASS |
| D12 night/telling | Night queue + report, telling what-needs-me, briefing all answer | PASS |
| D13 voice honesty | Status honest, TTS plain 503 refusal (no fake audio), local summary works | PASS |
| D14 settings | Theme persists, invalid theme 422 + old kept | PASS |
| D15 mobile QR states | LAN-off pairing refused 403, wrong code 404, devices list answers | PASS (full lifecycle not exercisable here; owner phone proof 2026-12-16 stands) |
| D16 backup/export | Backup runs; data export carries the demo work | PASS |
| D17 chat lifecycle | Create/rename/export/delete; deleted chat gone from history | PASS |
| D18 artifact delete | Removed; later read plain 404 | PASS |
| D19 every surface | All 21 tabs open clean desktop + mobile 390 with filled data, no overflow/page errors | PASS |
| D20 restart | Login works, demo doc + dark theme intact after backend restart | PASS after fix (below) |
| D21/D28/D31 logs | No Traceback in any leg | PASS |
| D22 streaming/Thinking | Mock reply streams; Thinking expands with real steps | PASS |
| D23 agent creates | From prompt: document, spreadsheet, note, goal, automation (draft), open-surface — visibly done | PASS (6/6) |
| D24 agent leg | No page errors | PASS |
| D25 agent storage | Doc+sheet stored; AI automation saved PAUSED, never auto-on | PASS |
| D26 undo per entry | Undo journal lists agent work; undoing the sheet entry removes only the sheet, doc kept | PASS |
| D27 telling/history | Telling answers after agent work; chat history listed | PASS |
| D29 providers | Providers list answers with local model configured | PASS |
| D30 mini model | Real `qwen2.5:0.5b` replies through Sangam stream, first + warm Hindi prompt | PASS (VM-contended timings 27–182 s across runs; not a laptop number) |

Final probe run: **40/40 checks passed** (exit 0; first run 34/40,
second 38/40 — failures analysed above).
Regression pins `tests/test_fix10_e2e.py` (5) + neighbours
`test_fix9_e2e` + `test_fix8_customer`: **14 passed** isolated
(`/dev/shm/sangam-fix10e`).

## Defect found and FIXED

**Fresh login reset every saved setting to defaults** (D20):
login carries the welcome language via `setSetting('language', …)`
*before* `startApplication()` loads settings. That queued a
whole-object save of the defaults object and bumped the revision,
which made `loadSettings()` return early
(`revision !== savedRevision`) without ever reading the server —
then the queued save PUT the defaults over the account's saved
settings. Net effect: set dark theme (or anything), log out, log
back in (or open a fresh browser), and every setting was back to
defaults. Reproduced end-to-end (theme dark via API → UI sign-in →
theme light on the server). Fix (`settings_store.js`): edits made
before the first load are remembered as pre-load edits; the server
load still runs and merges around them; no save fires before the
load merges; the pre-load edit flushes after. Pin:
`test_login_language_edit_cannot_reset_saved_settings`.

Probe-side corrections (not product defects, recorded honestly):
logout is 204; calendar fields are `starts_at`/`ends_at` +
`timezone`; backup route is `/api/backups/run`; knowledge search
indexes memory/files (demo marker seeded as memory); with no model
the composer *keeps* the typed prompt by design (never-lose rule)
with plain "No model yet" words — D05 asserts that, not a cleared
composer. A suspected draft-restore race was investigated and
disproved (stash A/B: original code restores the draft; the first
failure was fixed-wait timing on this contended VM, probe now
polls).

## Honest remaining

- The 4 Partials stay Partial: SG-0095 (by re-decision),
  SG-0184 + SG-0189 (live-provider runs), SG-0676 (live realtime
  voice). Wake word not shipped/faked. Image/voice/video
  generation needs a real engine/key — plain refusals verified,
  generation not.
- Mini-model timing here is VM contention, not evidence about the
  owner's laptop; his retest after a push he instructs is the
  real proof. No push made.
- QR full lifecycle still not exercisable in this VM (plain
  refusals verified); owner phone proof stands from 2026-12-16.
- 733 traceability rows sampled by journey family across rounds
  7–10, not each re-run individually.
