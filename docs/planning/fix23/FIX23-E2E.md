# FIX23-E2E — customer E2E round 23 (chat/Jarvis)

Round 23 worker CUSTOMER E2E/CHAT. Phases stopped, no new
features, no push/ZIP. Base `00a7a839`. Branch `fix23-e2e`,
worktree `~/workspace/sangam-fix23-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + REQ; 729 Implemented / 4 Partial / 0 Not (SG-0095,
SG-0184, SG-0189, SG-0676 stay Partial honestly). Core: tell
Sangam anything, it does it visibly with undo; two-way telling;
email/automations never auto-send/activate; draft never lost.
Fresh angles vs round 22: wrong-password/duplicate/weak plain
refusals + single-owner second-account refusal, agent
create/duplicate/export/delete-undo, document kinds
doc/sheet/slides/diagram + edit, automation manual run +
history, spoken instant an-hour/day-part/half-past forms, chat
archive/export/delete-undo, QR pairing LAN-off state,
media/voice/telling states, settings round-trip, mobile login.

Probe: `tests/e2e/probe_fix23_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Runs: 8/16-ish (probe crashed on
non-JSON chat export) → 14/16 → **16/16**. Intermediate failures:
J05/J08/J09 were product defects (below); J03/J04 probe-side
(duplicate registration is 403 single-owner; second register hit
the 429 rate limit after J03 attempts — J03's 403 already proves
registration closed); J09 export is markdown, probe now reads raw.

## Defects fixed (3 groups)

1. **Spoken instant forms fell through to the model.**
   "Timer for an hour / half an hour", "remind me in an hour /
   tomorrow morning / tonight / at half past five pm", "add a
   note buy milk", bare "ten divided by four", "double twenty
   one", "what day was yesterday", "undo last" were not instant
   commands — a no-model user got nothing. Worse, "remind me at
   half past five" (no am/pm) saved a due-less reminder titled
   with the whole phrase. Fix in `backend/instant_commands.py`:
   a/an + half-a/an timer amounts; leading+trailing in-an-hour /
   half-an-hour, day parts (morning 9, afternoon 15, evening 18,
   night/tonight 20), half/quarter past/to with am/pm; half-past
   without am/pm now refuses whole (ambiguous, never mis-saved);
   compound stated times still refuse; "add a note"; bare
   whole-message spoken sums (every token checked, ordinary chat
   untouched); double/triple/half without "of"; yesterday date;
   "undo last". FIX7/FIX8 pins listing tonight/an-hour/tomorrow-
   morning/half-an-hour as refusals updated — now honoured
   exactly. Frontend candidate shapes in step
   (`instant_commands.js`: add-a-note, yesterday, bare sums,
   double, undo-last; timer/remind shapes already covered).
2. **Deleting a custom agent had no undo.** It was the one delete
   with no journal entry: undo afterwards undid an older action
   and the agent stayed gone. Delete now journals
   `agent_restore` (config snapshot, same id; share token never
   journaled, restore comes back private with MCP off — same
   rule as automation restore forcing OFF) and returns
   `undo_journal_id`; hub confirm wording says undo exists.
3. **Deleting a chat had no undo.** Undo after chat delete found
   nothing (409) and the conversation stayed gone. Delete now
   journals `chat_restore` (chat + messages, same ids; share
   rows not journaled, pruned generated-media blobs not
   recreated; project/parent gone meanwhile → chat returns as
   the deleter's own, not dangling). Over-cap chats (>2M payload)
   honestly not journaled; sidebar confirm wording says
   "unless the chat is very large". Status stays 204.

Regression pins `tests/test_fix23_e2e.py` (7). Isolated
(`run_isolated_tests.py --cached-embeddings --scratch-dir
/dev/shm/s23e2e`): fix23+fix22+fix21+fix11+fix7-jarvis+fix8-chat+
agents+p48-undo **72 passed**; fix9–fix20 e2e set **41 passed**.
First-load pin: 449,999 → **450,050 B gz** (+51, budget 455,000
unchanged; `test_fix22_speed.py` exact pin fails until seam
re-pins merged — expected, not edited here).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS (8.8–9.1s) |
| J02 welcome→account | Namaste → create → composer | PASS |
| J03 auth refusals | Wrong password 401 plain, duplicate 403, weak 422, unknown user same as wrong password | PASS |
| J04 single-owner | Second account refused, its login fails, unauthenticated chat/doc/agent/notes 401 | PASS (register 429 rate-limit in probe; J03 403 proves closed) |
| J05 agent lifecycle | Create+duplicate+export; delete journaled, undo restores | PASS (was FAIL: undo undid a note, agent gone) |
| J06 document kinds | doc/sheet/slides/diagram saved; sheet edit sticks | PASS |
| J07 automation | Saved OFF; manual run recorded in history; still OFF | PASS |
| J08 spoken instant | An-hour/half-hour timer+reminder, tomorrow morning, tonight, half past five pm, add-a-note, word division, double, yesterday, undo last; half-past-no-am/pm refused, not mis-saved | PASS (was FAIL: 11/12 fell through, 1 mis-saved) |
| J09 chat lifecycle | Archive, export carries messages, delete journaled, undo restores chat+messages | PASS (was FAIL: undo 409 nothing) |
| J10 QR pairing | LAN off plain 403 with pointer, bogus approve 404, device list readable | PASS |
| J11 media/voice/telling | Statuses readable/honest; image generate no-engine plain 503 | PASS |
| J12 settings | Read → save → read round-trips | PASS |
| J13 mobile 390 | Login, composer, no overflow/errors | PASS |
| J14/J16 logs | No Traceback either leg | PASS |
| J15 REAL mini model | qwen2.5:0.5b two turns stream, Thinking present/expands, history after reload | PASS (74–107s under load; 0.5b reply quality is the model's) |

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked; TTS/STT/image
  generation have no engine here (plain refusal verified, real
  engine output unexercised); live providers/mailbox likewise.
  QR pairing full phone claim not exercised (LAN off here; his
  real phone proved pairing earlier).
- Chat restore: words/messages come back; share links stay
  dead, pruned generated-media blobs are not recreated, and a
  chat whose snapshot exceeds the 2M journal cap is not
  journaled. Agent restore: diary/knowledge-source/version
  rows cascade-deleted with the agent are not restored (config
  only, private, MCP off).
- Day-part hours are plain conventions (morning 9, tonight 20);
  "tonight" said after 20:00 rolls to tomorrow 20:00 via the
  existing day_at rule.
- Composer remains two-row/busier than ChatGPT's single row
  (UI worker's area). Cold local reply seconds-scale. No
  zero-defect claim; no push, no merge. His laptop/phone retest
  after a push he instructs is the real proof.
