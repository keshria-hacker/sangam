# FIX21-E2E — customer E2E round 21

Round 21 worker. Phases stopped, no new features, no push/ZIP.
Base `5efb76b0`. Branch `fix21-e2e`, worktree
`~/workspace/sangam-fix21-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Assigned journeys: welcome→account→login→chat
streaming/Thinking→documents/automation/image/audio/voice/
telling/undo/mobile QR/settings/no-AI, real mini model.
Fresh angles vs round 19 (draft/undo/email/settings-blob) and
round 20 (accessibility): single-owner second-register refusal +
unauth isolation, chat history lifecycle, document
edit/versions/duplicate-independence, workflow+automation hand
runs, telling reminder-due with quiet-hours control, QR pairing
honest states, data export/import restore, share-snapshot
publish/revoke, PAT lifecycle, file round-trip, chat
export/import dedupe, forgot/reset single-use + session revoke.

Probe: `tests/e2e/probe_fix21_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Runs: 15/21 →
19/21 → 22/23 → 24/25 → 24/25 → 25/25, then an intermittent J19
traceback (below), final rerun after the fix. Every intermediate failure was probe-side or correct
product behaviour, verified against code: second account is
refused by single-owner design (403 plain); chat create needs a
model id (`ollama:qwen2.5:0.5b`); a due reminder is held by
default quiet hours 22:00–07:00 until the customer turns them
off; pairing start on this virtual-adapter-only VM honestly
refuses 409 with Wi-Fi fix steps instead of issuing a dead QR;
settings PUT is a documented full-blob replace (probe now merges
like the frontend); login is rate-limited 5/min/IP, so the
reset flow's logins run after the phone sign-in. **One product
defect group was found and fixed:** intermittent disconnect
traceback in the real-model leg (J19, 24/25 on that run) —
reload/disconnect mid-stream cancelled the chat stream's own
session close (`stream_db`/`clarify_db` opened
`AsyncSessionLocal` directly), so SQLAlchemy terminated the
pooled aiosqlite connection and printed
`terminate_force_close() not implemented` in the owner's
console. This is the leftover FIX19 noted (only `get_db` was
shielded). Fix: `shielded_session()` in `database.py` (the
FIX19 shield, extracted), now used by `get_db` and both chat
stream sessions; pin
`test_shielded_session_close_survives_disconnect_cancel`.
Other own-session routes remain unshielded (honest remaining).
A second defect group was fixed in the test suite itself:
the QR pairing lifecycle tests (`tests/test_p7_2b_mobile_qr.py`,
6 tests) failed on any virtual-adapter-only machine because
they never stubbed adapter detection, so the request/approve/
claim lifecycle silently had no coverage exactly where it could
not run live. The fixture now stubs a Wi-Fi address; product
behaviour is unchanged (start still refuses 409 virtual-only,
J11). Regression pins `tests/test_fix21_e2e.py` (5) lock the
verified invariants (single-owner refusal, reset single-use +
session revoke, data export/import restore, probe coverage).
Isolated (`run_isolated_tests.py --scratch-dir
/dev/shm/sangam-fix21-e2e`): fix21+fix20+p7_2b **19 passed** (pre-stream-fix pins);
chat-export+fix19 **11 passed**; after the stream fix,
fix21+fix19 **9 passed**. (Two earlier isolated runs hit
/dev/shm full from parallel workers — disk-full errors, not
test failures; rerun clean.)

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02 welcome→account | Namaste welcome → create account → composer | PASS |
| J03/J03b login | Reload keeps session; wrong password plain 401 | PASS |
| J04 single-owner | 2nd register plain 403; unauth/wrong-token see none of owner's doc/workflow/email/memory/chat/settings | PASS |
| J05 chat lifecycle | Create/rename/archive/unarchive/export/list/delete, gone after | PASS |
| J06 documents | Edit saved, versions listed, duplicate, PDF real bytes | PASS |
| J07 automation | Workflow hand-run completes + history; automation manual run + history, draft was OFF | PASS |
| J08 image/audio/voice | Local image analyze works; generate/TTS plain 503, no fake output; statuses honest | PASS |
| J09 telling | Quiet hours off → due reminder reaches telling; ack-all | PASS |
| J10 undo | Instant note + say-undo removes; repeat undo plain | PASS |
| J11 mobile QR | LAN-off plain 403; LAN-on virtual-only plain 409 + fix steps, no dead QR; wrong code generic 404; no phantom devices | PASS (lifecycle unexercised here, see below) |
| J12 settings/data | Export dark → change light → import restores dark; junk import plain 422 | PASS |
| J13 no-AI life | Goal+task complete, calendar event, calculator exact | PASS |
| J14 knowledge | Memory searchable; after delete search drops it | PASS |
| J15b share | Project chat preview→publish→public token read→revoke→gone; wrong token 404 | PASS |
| J15c PAT | Create once, read works, list hides raw, revoke kills | PASS |
| J15d files | Upload/list/download exact bytes/delete/gone | PASS |
| J15e duplicate | Edit duplicate, original unchanged; delete dup gone | PASS |
| J15f chat export/import | Round-trip; re-import dedupes to one copy | PASS |
| J16 mobile | 390px filled account composer, no overflow/errors | PASS |
| J15 forgot/reset | Token single-use, old pw dead, new works, old session revoked, restore | PASS |
| J17/J19 logs | No Traceback in either leg | PASS |
| J18 REAL mini model | qwen2.5:0.5b reply streams, Thinking present/expands, history survives reload | PASS |

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- Full QR claim lifecycle (request→approve→claim-once cookie→
  revoke, deny) was **not** exercised end-to-end here: this VM
  has only a virtual adapter (198.19.0.2/30), so pairing start
  correctly refuses. The lifecycle is covered in-process by
  `tests/test_p7_2b_mobile_qr.py` (now stubbed to run here,
  11 passed in the isolated set above); QR was owner-proved on a
  real phone 2026-12-16. His laptop/phone retest after a push
  he instructs is the real proof.
- Image/audio generation with a real engine, live providers and
  real mailbox remain unexercised (no-engine honesty verified).
  Mini-model "Writing…" took ~10–34s across runs in this VM
  (0.5b, shared CPU); cold start 7–16s here. Desktop composer
  remains two-row/busier than ChatGPT's single row.
- No zero-defect claim; no push made, no merge.
