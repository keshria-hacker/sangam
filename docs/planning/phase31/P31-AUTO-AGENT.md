# P31-AUTO-AGENT — duplicate-run idempotency on every remaining entry path (Phase 31)

Branch `p31-auto`, base `eff22c31` (white-box/black-box verification
+ Q1–Q3 refinement complete). Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging.
No new routes/tools/tables/Alembic; one frontend file touched
(intent keys + pending guards), modules 155/155 parse + link,
slop 0 FAIL / 1 deliberate WARN. Email still has NO agent send
tool (pinned in the new suite); AI-drafted automations still
never auto-activate (draft repair below only makes a draft parse);
delete / publish / spend still wait for approval (approval
exactly-once audited — the P21 conditional transition + Q1
lost-race commit already hold on decide/always/answer, unchanged).
This closes the P28 leftover: bulk/app workflow runs took no
idempotency key — and the same hole on webhook, replay and both
partial re-runs.

Failing-first: `tests/test_p31_auto_agent.py` (13 tests; 12 failed
pre-fix, the email-guard pin passed).

## Findings fixed

- **Idempotency on every remaining workflow run entry path.**
  Manual runs took a key since P11/P19; App Mode, bulk, webhook,
  replay, rerun-changed and rerun-from-step did not, so a
  double-click, a hand-retried lost response, or a webhook caller
  re-delivering queued the whole flow again — duplicate spend and
  duplicate sends. All six now accept a key (webhook via the
  standard `Idempotency-Key` header; replay's body stays optional
  so old no-body callers work). Keys are stored derived — hashed
  with the operation and parent run — so one client key reused
  across different operations can never return the wrong
  operation's run, and a bulk key derives one key per input index:
  a retried bulk returns the runs it already queued and attempts
  only the missing remainder, so a mid-bulk daily-cap refusal
  stays honest on retry instead of duplicating the queued half.
  A webhook re-delivery returns the original run even if the owner
  has since disabled the workflow (it already happened; the reply
  is truthful), and reserved internal prefixes are refused on
  every path. Responses carry `deduplicated` so the UI can say
  plainly that the run was not run twice. The P19 partial unique
  index remains the concurrency authority (4 concurrent same-key
  bulks queue exactly once, pinned); a lost race refreshes the
  winner and the workflow row, so the bulk loop's next input does
  not die on an expired session row (MissingGreenlet).
- **Frontend intent keys.** The UI never sent a key at all — not
  even for manual/canvas runs — and bulk/App submits had no
  pending guard. One intent key per user action now rides every
  run submit (manual, canvas, App, bulk, replay, both partial
  re-runs): kept while the outcome is unknown (a lost response
  retried by hand returns the started run), rotated after success
  (deliberately running the same input again is a new run), and
  kept after a partial bulk refusal (retry queues only the
  missing runs). Bulk and App submits join the pending guard;
  bulk status now names refused runs and the reason instead of a
  bare queued count.
- **Budget reservations released on setup failure (P30
  leftovers).** A reservation taken before setup leaked for 24 h
  when setup then failed: custom-agent knowledge/skills/diary
  resolution, delegate `begin_run`/task creation, code-agent and
  agent-chat token-cap reads, a stream disconnect at the first
  yield, a `begin_run` failure inside a stream, the code-agent
  worktree-isolation early return, and inline trigger tasks.
  Streams now settle in a wrapper on every exit plus a response
  background task for a stream that is never iterated
  (exactly-once settling makes the extra calls no-ops after a
  normal finish, and actual usage still wins because it settles
  first). Crew start decomposed the task — a model call — before
  any reservation existed, spending past a hard-stop budget
  before the crew reservation decided; decomposition now reserves
  first like the decompose endpoint. Crew start/rerun settled
  only on `CrewError`; any other failure leaked — both now settle
  in `finally` with reported spend or zero.
- **Secret-scrub siblings.** `access_key` / `consumer_key` /
  `hmac_key`, verification/recovery/backup/security codes,
  one-time codes, and bank identifiers (`account_number`,
  `routing_number`, `sort_code`, `iban`) rode into shared
  bundles, run history/exports and labelled text forms.
  `sort_key` and `status_code` stay readable.
- **Weaker-model draft repair.** `steps`/`connections` for
  nodes/edges, `name` for a node's id, `source`/`target` (or
  `from_node`/`to_node`) edges, and a definition wrapped under
  `workflow`/`flow`/`automation` were refused outright; they are
  normalised only when the canonical field is missing, then full
  validation decides — still never saved, never activated.
- **Windows path trap.** A relative file path over 260 characters
  worked on Linux and failed on Windows (its classic path limit
  includes the workspace root); write paths that long are now
  refused plainly like the reserved-name traps.
- **Account budget (chat/llm estimate-then-record) deliberately
  unchanged.** It is a separate system with a recorded fail-open
  decision (D-P73-7) and per-call ledger semantics; reserving
  there would change chat refusal behaviour for every send and is
  not clearly superior without its own batch and live-provider
  evidence. The run-budget reservation system (P30) plus this
  batch's release fixes cover the agent/automation paths.

## Evidence

- New file: 13 passed. Pre-fix: 12 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p31auto`):
  P30+P29+P28+P27 auto/agent 71 passed; phase3 workflows +
  P3-16 crew 22 passed; Q1 calm + agent-usage SSE + P19+P21
  auto/agent 28 passed; agents 9 passed.
- Ruff: new test file clean; touched backend files at their
  pre-existing backlog counts (workflows_routes 1, agents_routes
  4, code_agent_routes 4, crew_routes 0, workflows 8,
  run_guardrails 1 — each identical to base). Frontend modules
  155/155 parse + link; slop 0 FAIL / 1 WARN.

## Honest leftovers

- Automation run-now, agent delegate/run and crew start still
  take no client idempotency key: their pending/lease guards stop
  a double-click in one tab, but a lost response retried by hand
  (or a second tab) can still start a second run, bounded by the
  caps/budgets. A key there needs run-row identity those paths do
  not all have yet — its own batch, not guessed here.
- A reservation whose stream response itself never completes its
  lifecycle (process death) still relies on the 24 h expiry —
  bounded and visible as reserved, never silent spend.
- Live legs unexercised (no keys/devices): a real webhook caller
  re-delivering, a weak local model drafting the repaired shapes,
  Windows laptop path-limit behaviour (simulated by length rule),
  real-phone/laptop retest still Abhishek's.
- Carried: event-trigger/scheduler cap refusals retry next
  poll/tick (P28); mutation-lock table growth (P20); a timed-out
  sync handler's thread may still apply its effect (P22);
  tool-result filters guard user-role content only (P25);
  lease-takeover schedule/check-state races (P29); a resumed
  sub-workflow child does not resume its parent (P28); account
  budget estimate-then-record by recorded decision (above).
