# P15-AUTO-AGENT — bounded idempotency for automation/agent effects (Phase 15)

Branch `p15-auto-agent`, base `d799a663` (Phase 14 complete).
Counts unchanged: 729/4/0. No push, no packaging, language held,
flagged decisions untouched, email still has NO send tool.
Shape unchanged: no new routes/tables/step types/tools
(45 step types / 46-entry catalogue, 62 agent tools).

## Method

Took the P14 honest leftover — "retry duplication is labelled, not
prevented; exactly-once would need per-step idempotency keys in every
target surface" — and built the bounded version where Sangam controls
the surface, with honest notes where it does not. Failing-first tests
in `tests/test_p15_auto_agent.py` (11 tests): pre-fix 9 failed /
2 passed (the passes pin behaviour that must not change: a duplicate
create after a failure still runs, no email send tool).

## Decision: stable intent keys, no new table

Each internal save step derives an **intent key**: SHA-256 of
(logical-run scope, step id, type, rendered payload). The scope is
the run id for a fresh run; a **resume inherits the original run's
scope** (recorded in the resumed row's existing `idempotency_key`
column under a `sangam-resume-scope:` prefix), so a step that landed
before a pause/failure/crash is recognised on resume. A new run, a
replay, a re-run-from-step, or an edited/redirected step (different
rendered payload) is a new intent and creates anew — a daily flow
still makes a new note each day. Direct `execute_definition` callers
get an ephemeral scope per execution (retries dedupe, executions
never merge); "Test this step" has no scope and keeps random ids.
The scope rides a contextvar so the `_run_node` signature every
wrapper already uses is unchanged, and parallel runs never share one.

Where the key lands, per surface (existing mechanisms only):

- **note_create / task_create / email_draft / email**: deterministic
  primary key from the intent key; a retry finds its own row and
  returns it with `deduplicated: true`. Send-mode email whose draft
  is already `sent` never sends again; an unsent draft from an
  interrupted send is completed, not duplicated.
- **calendar_create**: the key rides the existing
  `(user_id, external_uid)` unique constraint.
- **notify (inbox)**: the notification `dedup_key` is the intent
  key, not a fresh random id per attempt (the old code defeated the
  existing dedup column).
- **memory_save**: `save_memory(record_id=…)` returns the existing
  record for the same intent (another owner's record is never
  returned or overwritten).
- **file_append**: a tiny ledger record per intent in
  `<workspace>/.sangam-intents/` (hash + sizes only, never content;
  pruned after 30 days), written `pending` before the append and
  `done` after. A resume finding `pending` recognises a completed
  append, finishes a partial append with only the missing
  remainder, and appends honestly with a note if the file changed
  some other way in between.
- **file_write**: writing the same bytes again is recognised and
  skipped (mtime preserved).
- **workflow (sub-workflow)**: the child's scope derives from the
  parent step, so its internal saves dedupe on parent retry/resume.
- **http_request / notify webhook+ntfy**: a stable
  `Idempotency-Key` header on every attempt of a mutating request
  (the author's own header always wins; safe methods get none).

History notes now split three ways in plain language: recognised
("Sangam checks for the same save before creating, so a retry does
not make a duplicate"), key sent ("whether it does is up to that
server"), and the old honest warning only where exactly-once is
impossible here (llm/agent/skill/image/voice spend, Gotify pushes).
Interrupted-step pause notes say the same. The P14 retry-note pin
was updated to the new wording.

## Agent-live gap: duplicate create calls in one batch

A weaker model emitting the same create call twice in one batch
(same tool, identical arguments after repair) created two things.
`ToolExecutor.execute_multiple` now runs identical create/save calls
(`create_note`, `create_artifact`, `create_task`, `create_goal`,
`create_project`, `create_automation`, `create_eval_task`,
`calendar_create_event`, `email_create_draft`, `memory_save`,
`add_life_entry`) once per batch; the duplicate reports the first
result, marked `deduplicated`, with a plain note so the model does
not loop. If the first attempt failed, the identical call runs for
real (a genuine retry). Across batches/turns nothing is suppressed.
Approval gates are untouched (dedupe happens inside execution,
after approval, on exact names only).

## Evidence

- Failing-first: `tests/test_p15_auto_agent.py` 9 failed / 2 passed
  pre-fix; with P14, 20 passed post-fix (isolated runner,
  `--cached-embeddings`).
- Adjacent regression (isolated runner, `--cached-embeddings`):
  P11/P12/P13 auto-agent + P9/P10 agent-live + agent behaviour
  cluster 81 passed; P9 builder + P10 auto (+ P15/P14) 49 passed;
  phase3 workflows + workflow task controls 21 passed; P7-10 +
  P3-29 24 passed. Total neighbours 155 passed / 0 failed.
  (Runs on the shared `/tmp/p15-auto-agent` scratch were repeatedly
  destroyed by parallel batches filling the 512M tmpfs —
  `database or disk is full` artifacts only, and one combined run
  hit the 540 s cap under parallel load with 65 passing dots and
  no failures; the recorded neighbour runs therefore used a
  home-disk scratch in the worktree, removed afterwards. The
  P15+P14 20-passed run did complete on `/tmp/p15-auto-agent`.)
- Ruff: new test file clean; touched backend files at/below base
  counts (workflows 128 vs 129, executor 24 = 24, memory store
  20 = 20).
- No frontend touched; ARCHITECTURE gains the step-idempotency
  paragraph; shape numbers unchanged.

## Honest leftovers

- Exactly-once is still impossible where Sangam does not control
  the surface: model/image/voice spend, Gotify pushes, external
  servers that ignore `Idempotency-Key`, and an SMTP send that
  delivered but failed before recording `sent` (the draft is
  recognised, the mail itself cannot be un-sent).
- Fingerprint-less legacy checkpoints still reuse after an edit
  (P14 decision, unchanged); their steps now also dedupe by intent
  if they do re-run under the inherited scope.
- Playground stepping uses an ephemeral scope per step call, so an
  interrupted side-effect step re-stepped in the playground can
  still duplicate; saved runs (the durable path) are covered.
- The file-append ledger lives in the workspace (`.sangam-intents/`);
  deleting it by hand re-enables a duplicate append for that intent.
- Live legs still unexercised (real providers/phone/mailbox); the
  4 Partials stay Partial.
