# FIX8-CUSTOMER — customer requirements E2E + demo path + white/black-box

Owner order (2026-12-18): find the customer requirements, apply them in
Sangam, test end-to-end as a customer, fix every failure; college
submission demo path flawless. Phases stopped, no new features, no push.
Base `2b3c8559` (fix round 7 final). Branch `fix8-cust`.

Sources: `docs/planning/requirements/REQ-A…REQ-L`,
`FEATURE_TRACEABILITY.json` (729 Implemented / 4 Partially / 0 Not;
SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly), README demo
path, and FIX7-CUSTOMER journeys J01–J34 (48/48, not repeated here —
this hunt goes deeper per requirement family and adds white-box).

Probe: `tests/e2e/probe_fix8_customer.py` — real backend + Chromium,
fresh no-model account filled with customer work. A plain-words refusal
counts as PASS only where the requirement itself is honesty (no
engine/key/model); core no-AI work must actually work.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| C01 startup | Opens healthy, one calm banner, no warning flood | PASS (7.4 s here) |
| C02 welcome→account→composer | Welcome (Namaste + shloka), create account, land in chat | PASS |
| C03 no-model chat | Plain words, no raw error/page errors | PASS |
| C04 api login | Account works after UI create | PASS |
| C05 provider key | Saved; sentinel key never echoed in providers list | PASS |
| C06 office doc/sheet/slides | Create + export docx/odt/pdf/html/md/txt, xlsx/ods/csv/pdf, pptx/odp/pdf/md — real bytes, no AI | PASS |
| C07 sheet import | CSV in → XLSX out round-trip; junk XLSX plain 422 | PASS |
| C08 HTML export safety | No live `<script>`, `onerror`, or `javascript:` link in exported doc | PASS |
| C09 CSV safety | Formula cell (`=HYPERLINK…`) neutralised on export | PASS |
| C10 poster | SVG + PNG export bytes; script text escaped; bad design 422 | PASS |
| C11 diagram | Mermaid import-ir → export-svg; type catalogue listed | PASS |
| C12 image/audio/video | Local image analyze works, junk 422, generate honest 503 (no engine), media/voice status honest, transcript summary works | PASS |
| C13 code | Sandbox prints result; `import os` refused plainly | PASS |
| C14 automation/workflow | Builder create+run; cycle and bad trigger plain 422; templates listed | PASS |
| C15 calendar | Weekly recurrence stored; iCal newline-escaped (no injected SUMMARY), RRULE present, own-export re-import dedupes, search finds series | PASS after fix (below) |
| C16 calendar validation | Bad timezone + end-before-start plain 422 | PASS |
| C17 email honesty | Draft saves, send never fake-sends, bad address 422 | PASS |
| C18 knowledge/RAG | Memory + uploaded file both searchable by their text | PASS |
| C19 grounded answer | Citations, abstention, or plain no-model refusal — never fabricated | PASS (plain 503, no model here) |
| C20 files | `.exe` refused plainly; `../../etc/passwd.txt` name sanitised | PASS |
| C21 everyday tools | Calculator/convert/text-count/dates/money/password/JSON-tidy correct; calculator code-injection 422; habit create+check | PASS |
| C22 goals/tasks/projects/life | Goal+task, project export, life expense + export | PASS |
| C23 settings | Theme persists; invalid theme 422 and old value kept | PASS |
| C24 backup/export/import | Backup runs + lists; data export→import round-trips; no sentinel in export | PASS |
| C25 gateway/API | `/v1/models` + chat need the Sangam key (401 plain, not CSRF/500 for external tools); gateway status answers | PASS |
| C26 white-box unauth sweep | 15 protected GETs all 401 without a session | PASS |
| C27 white-box malformed sweep | 9 malformed requests all plain 4xx, never 500 | PASS |
| C28 OpenAPI | Served, 2,374 paths | PASS |
| C29 black-box filled desktop | All 21 tabs open clean with filled data, no overflow/page errors | PASS |
| C30 black-box filled mobile 390 | 8 key tabs, no overflow/page errors | PASS |
| C31 sentinel secret | Absent from all 118 responses and the server log | PASS |
| C32 server log | No Traceback | PASS |
| C33 README | Quick-start accurate (start.py, ports 5500/8001, welcome/account, no-key honesty, demo script link) | PASS |
| C34 Windows start (static) | `py` launcher preferred over Store stub, window kept open on failure, plain python.org guidance | PASS (static only) |
| C35 launcher ports | `BACKEND_PORT = 8001`, `FRONTEND_PORT = 5500` as documented | PASS |

Final probe run: **37/37 checks passed** (exit 0).
Regression pins `tests/test_fix8_customer.py` (3) + `test_fix7_customer`
(3) green isolated (`/dev/shm/f8cust`, `--cached-embeddings`): 6 passed.
Neighbours `test_p7_8_calendar` + `test_wb_code_whitebox`: 13 passed.

## Defects found and FIXED

1. **Model registration incomplete — 6 tables missing without import
   order luck** (white-box): `_register_models()` alone covered only
   182 of 188 tables; `agent_approvals` and the five `security_*`
   tables registered only because `backend.main` imports them first.
   Any entry point calling `init_db` without importing main first
   (scripts, test harnesses) created a database where saving a
   provider key, running a backup, and recording approvals failed
   with "no such table: security_audit" (plain 503, work not saved).
   Reproduced in-process before the fix. Fix
   (`mainfiles/backend/database.py`): `hooks` and
   `security_guardrails` join the registration list; fresh process now
   registers all 188. Pin:
   `test_register_models_complete_in_fresh_process` (subprocess, since
   in-suite imports pollute metadata and hid this).
2. **Calendar: re-importing Sangam's own .ics export duplicated every
   event** (C15): the export writes `UID:sangam-{event_id}@sangam` for
   manual events, which carry no `external_uid`, and import dedupe
   only matched `external_uid` — so a customer restoring their own
   export doubled their calendar, against the documented "re-importing
   updates in place". Fix (`mainfiles/backend/calendar_events.py`):
   resolve the own-export UID to the existing owned event; colour
   (not carried by iCal) and source survive the round-trip. Pin:
   `test_calendar_own_export_reimport_dedupes`.

Probe-side corrections (not product defects, recorded honestly):
export magic bytes are not always at offset 0 (md/csv carry a title/
header first); money conversion is `1 from = rate to` as its note
says; grounded-answer with sources but no model is a plain 503;
`/v1/models` correctly requires the Sangam key on a real server
(401) — the 200 seen in-process was TEST_MODE.

## Honest remaining

- The 4 Partials stay Partial: SG-0095 (by re-decision), SG-0184 +
  SG-0189 (live-provider runs), SG-0676 (live realtime voice). Wake
  word not shipped/faked. Image/voice/video generation need a real
  engine/key — plain refusals verified, generation not. Grounded
  answer composition needs a model — refusal verified, cited answer
  not re-proved here.
- Demo path verified here with no model; streaming chat + Thinking +
  Jarvis create/undo + phone QR were proved in FIX7-CUSTOMER
  (J24/J26–J32) and are not re-run in this probe. QR full lifecycle
  still not exercisable in this VM (virtual adapters); owner phone
  proof stands from 2026-12-16.
- Windows start verified statically only; the owner's laptop/phone
  retest after a push he instructs is the real proof. No push made.
- Data export carries settings + chats (its note says so); artifacts/
  calendar/memory move via their own exports and backups (C15/C22/C24
  verified) — there is no single-file whole-workspace export.
- 733 traceability rows sampled by journey family, not each re-run
  individually.
