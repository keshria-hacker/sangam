# FIX19-E2E — customer E2E round 19

Round 19 worker. Phases stopped, no new features, no push/ZIP.
Base `e8478332`. Branch `fix19-e2e`, worktree
`~/workspace/sangam-fix19-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Assigned journeys: welcome→account→login→chat
streaming/Thinking, real local mini model, documents/office
no-AI, automation draft-first never auto-activate, agent
creates+undo, voice/telling states, settings persistence,
restart/old-DB upgrade, draft never lost, email never sends.
Fresh angles vs round 18 (draft-reload, no-model prompt retained,
settings invalid-keeps-old, ai-assist saves nothing, real undo
journal, email confirm gates, malformed sweep, legacy/future
settings blob in the real DB file).

Probe: `tests/e2e/probe_fix19_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama in `~/workspace/local-models`, served on
127.0.0.1:11499 for the probe). Runs: first 16/17 (J09 undo
defect), then 16/17 (J03 restore lag under load — probe now
polls; product draft was saved), then 16/17 (J17 disconnect
traceback), final **17/17 checks passed** (exit 0). Regression
pins `tests/test_fix19_e2e.py` (4) + `test_p48_wake` +
`test_auth`: **129 passed** isolated
(`/dev/shm/sangam-fix19-e2e`); earlier fix19+p48+fix18+fix17
e2e: 48 passed.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02 welcome→account | Namaste welcome → create account → composer visible | PASS |
| J03 draft never lost | Unsent draft typed → reload → restored in composer | PASS (restore can lag seconds under VM load; poll) |
| J04 no-model chat | Plain "Connect a model first. Your draft is saved."; prompt retained | PASS |
| J05 mobile | 390px login → composer, no overflow, no page errors | PASS |
| J06 settings | theme/language/fontSize/density persist; invalid PUT 422 plain, old values kept | PASS |
| J07 office no-AI | Doc/sheet/slides create + docx/xlsx/pptx real bytes, no model | PASS |
| J08 automation draft-first | AI-assist no-model 409 plain + saves nothing; hand workflow/automation drafts stay OFF | PASS |
| J09 agent/instant + undo | Instant note journaled; journal undo and say-"undo" (no session handle) remove it | PASS after fix |
| J10 email never sends | Draft → send without confirm 422; confirm without account 422; duplicate stays draft; all listed drafts | PASS |
| J11 voice/telling | Voice status plain; telling settings round-trip, unknown key 422 plain; collect/list/ack-all | PASS |
| J12 malformed sweep | 14 malformed inputs (settings/email/workflow/automation/instant/documents/artifacts/telling) — no 500s, plain refusals | PASS |
| J13/J17 logs | No Traceback in either leg | PASS after fix |
| J14 restart | Settings, email draft, workflow draft, artifact survive restart | PASS |
| J15 old-DB upgrade | Legacy v0 settings blob in real DB migrates (theme/language kept, retired key dropped, bad fontSize reset); future-version blob untouched, defaults served | PASS |
| J16 REAL mini model | qwen2.5:0.5b reply streams in UI, Thinking present/expands, no errors | PASS |

## Defects found and FIXED

1. **Instant "say undo" removed nothing after reload** (J09):
   instant note/reminder creates promised "Say undo to remove
   it" but the undo handle lived only in frontend session
   memory and no undo-journal entry existed — after a reload,
   in another tab, by voice or via API, "undo" answered
   honestly that there was nothing and the note/reminder
   stayed. Fix: creates are journaled in the same transaction
   (`note_delete` / `life_delete`, actor `instant`, fingerprint
   guarded); backend instant "undo" undoes the newest pending
   instant entry (skipping already-deleted ones, scope stays
   instant-only so a spoken undo cannot silently reverse
   agent/manual journal entries); frontend session undo now
   consumes the journal entry exactly once instead of deleting
   directly and leaving a stale pending entry. Help/undo text
   updated to the true scope. Pins:
   `test_instant_note_undo_survives_without_session_handle`,
   `test_instant_reminder_journaled_and_say_undo_removes`,
   `test_instant_undo_nothing_pending_is_plain`.
2. **Disconnect traceback in owner console** (J17): a client
   disconnect mid-request cancelled the request task and the
   `get_db` session close with it; SQLAlchemy terminated the
   pooled aiosqlite connection and printed a traceback
   (`terminate_force_close() not implemented`). Fix: `get_db`
   shields the session close so the connection returns to the
   pool cleanly in the background; cancellation still
   propagates. Pin:
   `test_get_db_close_survives_client_disconnect_cancel`.
   Note: routes opening their own `AsyncSessionLocal` are not
   covered by this shield.

Probe-side notes (not product defects): J03 draft restore can
lag several seconds under VM load (saved draft was present;
probe polls up to 12s now). Telling settings reject unknown
keys (`quiet_hours` is not a key) with a plain 422 — correct.

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- Spoken-replies instant setting undo is still session-only
  (frontend setting; its message does not promise undo).
  Instant undo scope is instant actions only, by design.
- Sessions opened outside `get_db` can still print the
  disconnect terminate traceback; only the request dependency
  is shielded.
- Image/audio generation with a real engine, live providers,
  real mailbox send, and the full QR lifecycle were not
  exercised (no-engine / never-send honesty verified instead).
  Mini-model reply took ~6–22s of "Writing…" across runs in
  this VM (0.5b, shared CPU); cold start 8.6–16.8s here.
- No push made, no merge; his laptop/phone retest after a push
  he instructs is the real proof.
