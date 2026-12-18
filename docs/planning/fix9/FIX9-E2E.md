# FIX9-E2E — customer E2E + white/black-box + mini model

Round 9 batch. Phases stopped, no new features, no push.
Base `8f867a1d` (fix round 8 final). Branch `fix9-e2e`,
worktree `~/workspace/sangam-fix9-e2e`.

Sources: `docs/planning/requirements/REQ-A…REQ-L`, `EPICS.md`
(19 epics / 90 stories / 761 points), `FEATURE_TRACEABILITY.json`
(**733: 729 Implemented / 4 Partially / 0 Not**; SG-0095, SG-0184,
SG-0189, SG-0676 stay Partial honestly). FIX7 journeys J01–J34 and
FIX8 journeys C01–C35 are not repeated; this hunt goes at the
account/isolation/version/scope edges and sweeps the whole API.

Probe: `tests/e2e/probe_fix9_e2e.py` — real backend + Chromium,
fresh no-model account filled with customer work, mock-provider
Jarvis leg, and the real local mini model `qwen2.5:0.5b` (Ollama,
`~/workspace/local-models`) through Sangam's chat stream.
A plain-words refusal counts as PASS only where the requirement
itself is honesty (no engine/key/model); core no-AI work must work.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| E01 startup | Opens healthy, one banner, no warning flood | PASS (9–15 s here) |
| E02 welcome→account→composer | Welcome (Namaste + shloka), create account, land in chat | PASS |
| E03 no-model chat | Plain words, no raw error/page errors | PASS |
| E04 account lifecycle | Registration closes after first account (single-owner, plain 403), wrong password plain 401, correct login works | PASS |
| E05 provider key | Saved; sentinel swept in E23/E28 | PASS |
| E06 isolation | Unauthenticated/bogus-token caller cannot read/write/export/delete filled artifact/note/event/workflow/goal/chat; no list/search/memory leak | PASS |
| E07 integrity | Filled work intact after unauthenticated attempts | PASS |
| E08 CSRF | Cookie-session mutation without/with wrong token 403, with token works; Bearer header exempt by design (not ambient) | PASS |
| E09 documents | Update + version history (2 versions) + Hindi/emoji/₹ round-trip in export | PASS |
| E10 stale save | Stale `expected_version` refused 409, current content kept | PASS |
| E11 sheets/slides | Create + CSV/PPTX real bytes, no AI | PASS |
| E12 design/diagram | Types listed, mermaid import→SVG; junk diagram imports nothing (`diagram: null` + line errors, never fake/500) | PASS |
| E13 image/audio/video/voice | Local image analyze + transcript summary work; generation/TTS honest plain 503, status honest | PASS |
| E14 automation/workflow/night | Automation run+history, workflow run+history+bundle (no sentinel), night briefing queue+report | PASS |
| E15 automation delete | Removed from list | PASS |
| E16 telling/instant | What-needs-me + collect + briefing answer; 7 instant no-model commands (time/date/open documents/open calendar/what needs me/create note/remind) all answer plainly | PASS |
| E17 mobile QR states | LAN-off pairing refused 403; LAN-on plain 409 virtual-adapter refusal in this VM; wrong code 404 | PASS (full lifecycle not exercisable here; owner phone proof 2026-12-16 stands) |
| E18 settings | Theme persists, invalid theme 422 + old kept, profile answers | PASS |
| E19 API token | Read-scope PAT reads, cannot write (403), revoke kills it (401 after) | PASS |
| E20 malformed/edge | Oversize/null-byte/wrong-type/traversal/bad-JSON/div-zero/huge-power inputs never 500; 5,000-char artifact title bounded to 200 (defect fixed, below) | PASS after fix |
| E21 white-box GET sweep | **All 506 OpenAPI GET routes** authenticated: zero 500s, zero errors | PASS |
| E22 white-box mutating sweep | **All 379 parameterised POST/PUT/PATCH/DELETE routes** with bogus id + empty body: zero 500s (dangerous no-id actions excluded by name) | PASS |
| E23 white-box unauth | Unauthenticated 200s are only public-by-design (`/api/health`, `/api/public/page`, `/api/public/embed.js`, `/api/opensearch.xml`, `/api/opensearch-suggest`, `/api/chats/shared`, `/api/auth/status`) and leak no filled work or secret | PASS |
| E24 black-box desktop | All 21 tabs open clean with filled data, no overflow/page errors | PASS |
| E25 black-box mobile 390 | All 21 tabs, no overflow/page errors | PASS |
| E26 logout | Logout revokes the session token | PASS |
| E27 forgot/reset | Loopback reset token single-use (replay 400), new password works, old password dead, ghost user gets no token | PASS |
| E28 sentinel/log | Sentinel absent from all responses + server log; no Traceback | PASS |
| E29 weak password | Refused plainly at register (422) | PASS |
| E30 chat streaming | Streaming reply in UI (mock provider) | PASS |
| E31 Thinking | Expands with real steps | PASS |
| E32 agent creates | From prompt: document, spreadsheet, automation (draft), open-surface — all visibly done | PASS (4/4) |
| E33 agent leg | No page errors | PASS |
| E34 agent storage | Doc+sheet really stored; AI automation saved PAUSED, never auto-on | PASS |
| E35 undo/telling/history | Undo journal lists (3) + undo-last works; telling answers; chat history listed | PASS |
| E36 mini model | Real `qwen2.5:0.5b` replies through Sangam stream, first + warm | PASS (final run first 5.0 s, warm 10.5 s; an earlier contended run took 58.4 s / 26.3 s on this shared-CPU VM — neither is a laptop number) |
| E37 providers | Providers list answers with local model configured | PASS |
| E38 restart | Account + work intact after backend restart | PASS |
| E39 mini-model log | No Traceback | PASS |

Final probe run: **43/43 checks passed** (exit 0).
Regression pins `tests/test_fix9_e2e.py` (6) + neighbours
`test_fix8_customer` + `test_fix7_customer`: **12 passed** isolated
(`/dev/shm/sangam-fix9e2e`).

## Defects found and FIXED

1. **Artifact title unbounded against a String(200) column**
   (E20): `Artifact.title` is `String(200)` persisted whole
   (SQLite ignores the width), and `ArtifactIn` already bounds
   `type`/`language` for exactly that reason — but `title` was
   unbounded in both `ArtifactIn` (`artifact_staging.py`) and
   `ArtifactUpdate` (`artifacts_routes.py`), so a 5,000-character
   title stored whole and rode into lists/exports. Reproduced
   end-to-end before the fix (201, title stored at full length).
   Fix: schema validator truncates title to 200 on create and
   update — truncate rather than reject, because agent/chart-
   generated titles can legitimately run long and the customer
   must never lose work over its title. Pin:
   `test_long_artifact_title_bounded_to_column_work_kept`.

2. **Refused WebSocket close traceback** (E28): the run-events
   socket (`/api/runs/events/ws`) accepts, waits up to 5 s for the
   first-message auth, then closes 4401 — but when the client had
   already disconnected in that window (browser context closed /
   session revoked), `websocket.close()` raised inside uvicorn's
   websockets protocol (`AttributeError: transfer_data_task`) and
   the server log carried an "Exception in ASGI application"
   Traceback for a routine refused socket. Timing-dependent:
   one full probe run passed E28, the next failed it with the
   traceback in the log (sentinel was absent throughout). Fix
   (`runs_routes.py`): both refusal closes (4403 origin, 4401
   unauthenticated) go through `_ws_close_quietly`, which
   suppresses close errors — refusing a dead socket is not an
   error. Pin: `test_refused_ws_close_on_dead_socket_never_raises`.

Probe-side corrections (not product defects, recorded honestly):
Sangam is single-owner — a second registration is a plain 403 by
design, so "owner isolation" is tested as unauthenticated/bogus-
token isolation plus PAT scope limits; Bearer-header auth is
CSRF-exempt by design (cookie sessions are not); a fresh login
revokes the previous session, so the probe re-logs-in after the
cookie/black-box legs; stale-save protection keys on
`expected_version`; junk diagram import is a designed
`diagram: null` + errors answer; night agent tasks need task
text (briefing kind used); PAT creation needs explicit scopes.

## Honest remaining

- The 4 Partials stay Partial: SG-0095 (by re-decision),
  SG-0184 + SG-0189 (live-provider runs), SG-0676 (live realtime
  voice). Wake word not shipped/faked. Image/voice/video
  generation needs a real engine/key — plain refusals verified,
  generation not. Grounded-answer composition needs a model.
- Mini-model timing here varied with VM contention (5–58 s
  first reply, heartbeat streaming throughout); that is not
  evidence about the owner's laptop, where the retest after a
  push he instructs is the real proof. No push made.
- QR full lifecycle still not exercisable in this VM (virtual
  adapters, plain 409 verified); owner phone proof stands from
  2026-12-16.
- The white-box mutating sweep excludes dangerous no-id actions
  by name (logout/password/revoke-all/cert/prune/restore/
  shutdown/delete-account/pairing/claim/approve/send/run-due)
  and streaming/download/public paths; those families are
  covered by the journey checks above and earlier rounds.
- 733 traceability rows sampled by journey family, not each
  re-run individually.
