# FIX24-E2E — customer E2E round 24

Round 24 worker CUSTOMER E2E. Phases stopped, no new features,
no push/ZIP. Base `68d456d0`. Branch `fix24-e2e`, worktree
`~/workspace/sangam-fix24-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + REQ; 729 Implemented / 4 Partial / 0 Not (SG-0095,
SG-0184, SG-0189, SG-0676 stay Partial honestly). Core: tell
Sangam anything, it does it visibly with undo; two-way telling;
email/automations never auto-send/activate; draft never lost.
Fresh angles vs round 23: draft across reload, search/list of own
work, delete+undo sweep of the clicked REST deletes, goal/task/
calendar lifecycle, data-export/backup, telling surfaces, voice
no-engine honesty, spoken verb-arithmetic/next-weekday/add-task
forms, mobile instant answer, real mini model.

Probe: `tests/e2e/probe_fix24_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Runs: 10/14 → 11/14 → **14/14**.
Intermediate failures: J04/J09 product defects (below); J03/J05
probe-side shapes (web-search endpoint, task/calendar payloads);
J02 draft timing under parallel load (probe now polls); J13
second turn slower than the probe window under load (window
widened; 89–152s legs, reply quality is the 0.5b model's). One
self-inflicted notebook 500 (journal block first landed in the
update handler) was caught by J04/J12 and fixed before commit.

## Defects fixed (2 groups)

1. **Clicked deletes had no undo.** Deleting a document, project,
   workflow, notebook or saved prompt through the REST routes
   wrote no undo-journal entry (document/workflow only journaled
   via the agent tool), so undo afterwards undid an older action
   (or found nothing) and the thing stayed gone. All five now
   journal in the delete transaction and return
   `undo_journal_id` where the body allows (project stays 204):
   document restores with version history; workflow restores
   turned OFF with webhook secrets never journaled; new
   `notebook_restore` / `prompt_restore` / `project_restore`
   inverses restore the same id. Honest limits: notebook
   sources/notes/insights and project file/document links
   cascade-deleted are not recreated; project chats/tasks were
   detached (kept unscoped) at delete and are not re-linked.
2. **Spoken instant forms fell through to the model.** Verb
   arithmetic ("divide 100 by 4", "multiply 6 by 7", "subtract 5
   from 20", "add 5 and 7"), spaced lists ("average of 10 20
   30"), "remind me next monday / next week" (leading + trailing,
   optional stated clock time; compound times still refuse
   whole), "add task buy milk" / "create a task to…" (goal-less
   task, journaled `task_delete` so say-undo removes it),
   "save note …" (no "a"), "what date is tomorrow" were not
   instant commands — a no-model user got nothing. Next
   <weekday> is the strictly-future occurrence at 9am unless a
   time is stated; next week is seven days on. FIX13 pin listing
   "next week at 9 am" as a refusal updated — now honoured
   exactly. Frontend candidate shapes in step
   (`instant_commands.js`, incl. `instant_task` undo handle).

Regression pins `tests/test_fix24_e2e.py` (6). Isolated
(`run_isolated_tests.py --cached-embeddings --scratch-dir
/dev/shm/s24e2e`): fix24+fix23+fix13+fix17+p48-undo+p49-undo+
p7-artifact/prompts **46 passed**. First-load pin unchanged
451,573 B gz (budget 455,000; pin test passes as-is).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS (12.6s; 48.1s under load) |
| J02 welcome→account→draft | Namaste → create → composer; unsent draft survives reload | PASS |
| J03 search/list | Own chat/doc/note work findable | PASS |
| J04 delete+undo sweep | Artifact/project/workflow/notebook/prompt delete → undo restores each | PASS (was FAIL: all five unjournaled) |
| J05 goal/task/calendar | Goal + task complete + event; iCal carries event | PASS |
| J06 export/backup | Data export carries work; backups list clean | PASS |
| J07 telling | Reminder surfaces readable/clean | PASS |
| J08 voice honesty | Status readable; TTS/STT no-engine plain refusal | PASS |
| J09 spoken instant | Verb arithmetic, spaced average, next monday/week, add task, save note, tomorrow date | PASS (was FAIL: 10/10 fell through) |
| J10 automation | Saved OFF stays OFF | PASS |
| J11 mobile 390 | Login, composer, instant answer, no overflow/errors | PASS |
| J12/J14 logs | No Traceback either leg | PASS |
| J13 REAL mini model | qwen2.5:0.5b two turns stream, Thinking present/expands, history after reload | PASS (89s final run) |

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked; TTS/STT/image
  generation have no engine here (plain refusal verified, real
  engine output unexercised); live providers/mailbox likewise.
  QR pairing full phone claim not exercised this round.
- Restore limits above (notebook children, project links/
  re-linking, workflow run history/webhook secrets, over-cap
  document snapshots honestly not journaled).
- "Next week" = seven days on at 9am (or stated time), a plain
  convention; "next monday" said on a Monday means the Monday
  of next week, never today.
- Composer remains two-row/busier than ChatGPT's single row
  (UI worker's area). Cold local reply seconds-scale, much
  slower under parallel load. No zero-defect claim; no push,
  no merge. His laptop/phone retest after a push he instructs
  is the real proof.
