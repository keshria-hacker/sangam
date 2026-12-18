# FIX11-E2E — customer E2E round 11

Round 11 batch E. Phases stopped, no new features, no push.
Base `a5f4c3d7` (fix round 10 final). Branch `fix11-e2e`,
worktree `~/workspace/sangam-fix11-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points), `FEATURE_TRACEABILITY.json` (**733: 729 Implemented /
4 Partially / 0 Not**; SG-0095, SG-0184, SG-0189, SG-0676 stay
Partial honestly). FIX7 J, FIX8 C, FIX9 E and FIX10 D journeys are
not repeated; this round takes deeper/adversarial customer angles:
keyboard-only welcome, unicode/Hindi work, session supersession,
import round-trips, file/media byte fidelity, QR states, an
old-database upgrade, agent-delete approval, XSS in chat.

Probe: `tests/e2e/probe_fix11_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider Jarvis leg, and the real
local mini model `qwen2.5:0.5b` (Ollama, `~/workspace/local-models`,
port 11499) through Sangam's chat stream. A plain-words refusal
counts as PASS only where the requirement itself is honesty (no
engine/key/model/LAN); core no-AI work must work.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| F01 cold start | Healthy, one banner, no warning flood | PASS |
| F02 welcome→account | Keyboard Enter from Namaste welcome → create account → composer, no page errors | PASS |
| F03 no-model Hindi chat | Plain "No model" words; Hindi/₹ prompt kept verbatim, never lost | PASS |
| F04 sessions | Second browser login supersedes first plainly (401, deliberate single-session design; phone uses its own paired token), settings persist, surviving session works | PASS |
| F05 documents/sheets | Hindi doc marker+text inside docx; sheet `=SUM` formula survives xlsx, CSV rows plain (formula neutralised) | PASS |
| F06 chat export→import | JSON export re-imports; **re-importing the same file dedupes** (defect fixed below) | PASS after fix |
| F07 chat lock/archive | Locked chat refuses writes 423, still reads; archive works | PASS |
| F08 files | Hindi text upload → download byte-identical, searchable, delete → 404 | PASS |
| F09 media | PNG upload/export/delete; image generation with no engine plain 503, no fake image | PASS |
| F10 design/diagram | Poster PNG real bytes; Mermaid diagram SVG carries node text (**semicolon defect fixed below**) | PASS after fix |
| F11 automation/workflow | Enable/disable transitions; workflow run succeeds, output carries template text | PASS |
| F12 night/telling | Night item queued+cancelled; telling collect/ack/what-needs-me plain | PASS |
| F13 voice states | Instant commands incl. Hindi answer no-model; TTS plain 503, STT plain refusal, status honest | PASS |
| F14 data export/import | Export carries the work; import applies + persists in settings | PASS |
| F15 mobile QR states | LAN-off pairing refused 403; LAN-on in this VM plain 409 (only virtual adapters — phone cannot reach them). Full claim-cookie lifecycle not exercisable here; owner phone proof 2026-12-16 stands | PASS (states) |
| F16 every surface | All 21 tabs open clean desktop + mobile 390, filled data, no overflow/page errors | PASS |
| F17 old-DB upgrade | Dropped newer table (`undo_journal`) + migrated column (`chats.locked`) heal on restart; account, Hindi doc, chats intact; undo answers; no Traceback | PASS |
| F18/F29/F31 logs | No Traceback in any leg | PASS |
| F19 streaming/Thinking | Mock reply streams; Thinking expands with real steps | PASS |
| F20 XSS in chat | `<script>`/img-onerror in a chat message never executes in the UI | PASS |
| F21 agent creates | From prompt: document, spreadsheet, automation (draft), open-surface | PASS (4/4) |
| F22 agent leg | No page errors | PASS |
| F23 agent storage | Doc+sheet stored; AI automation saved PAUSED, never auto-on | PASS |
| F24/F25 agent delete | Delete attempt answered in UI; document **not** silently deleted (approval gate/refusal; doc kept) | PASS |
| F27 undo per entry | Undoing the sheet entry removes only the sheet, doc kept | PASS |
| F28 telling/history | Telling answers after agent work; chat history listed | PASS |
| F30 mini model | Real `qwen2.5:0.5b` replies through Sangam stream, first + warm Hindi prompt | PASS (VM-contended 27 s here; not a laptop number) |

Final probe run: **35/35 checks passed** (exit 0; first run 30/35,
second 34/35 — failures analysed below).
Regression pins `tests/test_fix11_e2e.py` (3) + neighbours
`test_fix10_e2e` + `test_chat_export` +
`test_p3_10_diagram_import_export`: **38 passed** isolated
(`/dev/shm/sangam-fix11e2e`); `test_p7_1_foreign_import_temporary`
separately **6 passed**. (One combined run hit `/dev/shm` full
from parallel batches — `database or disk is full` — and was
rerun clean; not a product failure.)

## Defects found and FIXED

1. **Sangam chat re-import duplicated history** (F06): foreign
   (ChatGPT/Claude/Gemini) imports dedupe by content fingerprint,
   but Sangam's own transcript import created a new copy every
   time — export a chat, import the file twice (restore after a
   ZIP move, double file-pick) and history duplicates; the import
   preview even hardcoded `duplicate_count: 0`. Fix
   (`chats_routes.py`): same fingerprint recipe as foreign import
   (title + ordered role/content) for Sangam transcripts, stamped
   as `import_source="sangam"` + `import_fingerprint`; a
   non-legacy re-import returns the existing chat with
   `deduplicated: true`; preview reports the real duplicate
   count. An edited transcript fingerprints differently and
   imports as a new chat. Legacy ownerless imports keep their
   claim flow unchanged. Pin:
   `test_sangam_transcript_reimport_dedupes`.
2. **Mermaid semicolon statements silently lost** (F10): valid
   Mermaid `graph TD; A-->B` imported as an **empty** diagram with
   `valid: true` and no warning (the header swallowed the rest of
   its line); `A-->B; B-->C` lost node B. Fix
   (`diagram_import.py`): split each line into statements on
   top-level semicolons, respecting quotes and node brackets
   (`A["a;b"]` stays one label). Pin:
   `test_mermaid_semicolon_statements_import_fully`.

Probe-side corrections (not product defects, recorded honestly):
chat JSON export needs `?format=json` (default is markdown);
file upload returns `file_id`; automation update is PUT with the
full payload (not PATCH); workflow runs are async (poll to
`succeeded`); the UI sign-in supersedes the API session
(single-session design, F04), so the probe re-logs-in after UI
legs before API assertions.

## Honest remaining

- The 4 Partials stay Partial: SG-0095 (by re-decision),
  SG-0184 + SG-0189 (live-provider runs), SG-0676 (live realtime
  voice). Wake word not shipped/faked. Image/voice/video
  generation needs a real engine/key — plain refusals verified,
  generation not.
- QR full lifecycle still not exercisable in this VM (virtual
  adapters only; plain 403/409 states verified); owner phone
  proof stands from 2026-12-16.
- Mini-model timing here is VM contention, not evidence about the
  owner's laptop; his retest after a push he instructs is the
  real proof. No push made.
- 733 traceability rows sampled by journey family across rounds
  7–11, not each re-run individually.
