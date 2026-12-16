# P36-AUTO-AGENT — eval family exactly-once + budget gate, proposal transitions exactly-once (Phase 36)

Branch `p36-auto`, base `684d0db5` (Phase 35 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims`),
no new routes/tools/step types/settings, **no Alembic
migration**. 2 frontend files touched. Email still has NO agent
send tool (pinned in the new suite); proposals are still never
auto-applied — apply stays a human decision, now applied exactly
once; AI-drafted automations still never auto-activate (nothing
here activates anything). This closes the P35 leftover: the
eval-suite run was the largest remaining multi-call sibling
(cases × models + judge, no key, no global reservation), with its
proposal evaluate/draft siblings and the eval-task run beside it.
Foreground streaming / crew rerun (P33), debate/council (P34)
and compare (P35) were verified, not repeated.

Failing-first: `tests/test_p36_auto_agent.py` (14 tests;
12 failed / 2 passed pre-fix — the email-guard pin and the
apply race, which SQLite locking happened to serialise).

## Findings fixed

- **Eval-suite run exactly once + budget gate.**
  `POST /eval-suites/{id}/run` spent up to 200 model calls plus
  judge calls with no client idempotency key and no global
  budget reservation — a double-click, a lost response, or a
  restored draft spent every leg again, and a hard-stopped
  account could still spend via eval. It now reserves the worst
  case per model leg (longest case prompt + system, × cases,
  `max_tokens` output, priced per model) plus the judge leg
  (prompt + rubric + reply allowance, 300 output) against the
  global budget **before** claiming the intent
  (`eval-suite-run`): a budget refusal (429, pinned, incl. a
  hand-edited corrupt cap row) burns no intent; the twin that
  loses the claim settles its own reservation at zero and
  replays the winner's durable run + results with
  `deduplicated: true` and plain words (4-way concurrent
  pinned: one execution, one run id); a still-running twin
  answers a plain 409, a recorded failure a scrubbed 502,
  never a fake empty result. Reserved internal key prefixes
  are refused (422); an undecidable claim fails closed (503,
  nothing starts, pinned). The run row is committed before any
  model call, so the start is durable and no write lock is held
  across calls (a concurrent twin's reservation/claim is never
  lock-starved into a misleading 429). Usage is not reported by
  the completer, so reservations settle at zero (compare/team
  precedent) — the gate bounds the start; no spend numbers are
  invented.
- **Judge calls count toward the run cap.** `MAX_RUN_CALLS`
  (200) counted only cases × models: 200 model calls could
  quietly add 200 judge calls on top (400 total). The cap now
  counts judge calls too and says so in the refusal (pinned:
  60 judge cases × 2 models = 240 refused, nothing runs).
  Behaviour change, deliberate: a judge run that previously fit
  by ignoring judge calls may now need fewer cases/models.
- **Proposal evaluate exactly once + per-proposal mutex.**
  Evaluate is two full suite runs (baseline + candidate) and
  was check-then-act on status: same-key retries re-spent both,
  and two different intents could evaluate one proposal at once
  and interleave baseline/candidate writes. It now reserves
  both executions, claims the intent (`eval-proposal-evaluate`,
  replay returns the original proposal + gate verdict, incl.
  after the proposal was approved), and takes a per-proposal
  active claim across intents (released on completion; no
  resource id, so a holder that dies leaves a stale claim the
  next attempt takes over instead of wedging the proposal) —
  concurrent different-key evaluates: one spends, the rest get
  a plain 409 (4-way pinned). The verdict write itself is
  conditional on the proposal still being evaluable, so a
  reject/approve landing mid-evaluation is not overwritten
  back to `evaluated`.
- **Model-drafted proposals exactly once.** Draft-from-failures
  with a model spent a call and created a duplicate proposal on
  every retry; it now reserves + claims
  (`eval-proposal-draft`, replay returns the original proposal;
  the deterministic no-model draft claims too, so a retry never
  duplicates the proposal). A recorded drafting failure replays
  as that failure.
- **Eval-task run exactly once + budget gate.**
  `POST /evals/tasks/{id}/run` (up to 4 legs, unbounded model
  ids) had no key and no reservation. It now reserves per leg,
  claims (`eval-task-run`) with the result ids minted up front
  and named on the claim, so a replay returns exactly the
  original stored results; model ids are bounded at the door
  (≤200, 422 pinned); no per-leg flush, so no write lock is
  held across model calls. An unapproved task still refuses
  before any claim, so approving and retrying the same intent
  runs for real (pinned).
- **Secret-scrub siblings.** Eval replies were stored raw: a
  model echoing a labelled credential persisted it in
  `eval_suite_results.reply` / `eval_results.reply`, judge
  notes could echo it into checks, and a model-drafted
  candidate could carry it into an applied prompt. Replies are
  now scored raw, then stored scrubbed (`scrub_replay_value`,
  the stronger labelled-secret scrubber); checks JSON, offline
  supplied replies, eval-task replies/excerpts and model
  drafts are scrubbed the same way (pinned: no leak in first
  answer or replay). Manual proposal text is the user's own
  and is left as typed.
- **Proposal transitions exactly once.** Approve/reject/apply/
  rollback were check-then-act: concurrent applies could
  snapshot and rewrite the prompt repeatedly, and a reject
  after a reject flipped state silently (and, once conditional,
  reading the expired row after rollback 500ed — fixed by
  capturing status first). All four are now conditional
  transitions in the same commit as their effects (apply:
  snapshot version + prompt rewrite; rollback: prompt restore);
  losers get a plain 409. Reject is now only from
  proposed/evaluated/approved (rejecting an approved proposal
  stays a legitimate later decision, applied once; approve
  cannot resurrect a rejected proposal — pinned).
- **Frontend intent keys + draft repair.** Suite run, proposal
  evaluate and draft (evalsuites.js) and eval-task run
  (routing/routes.js) now send one key per user intent scoped
  to the exact form content, kept only while the outcome is
  unknown (network failure, 409 still-running) and rotated
  after a definitive answer — a deliberate re-run still runs, a
  lost response retried by hand re-shows the original, and the
  status/toast says plainly it was not run again. Slots are
  module-level so they survive the detail re-render.

## Evidence

- New file: 14 passed. Pre-fix: 12 failed / 2 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p36auto`):
  P8 eval suites + eval routing cluster + P35 auto agent
  48 passed.
- Ruff: tests file clean; touched backend delta vs base is
  only TID252 relative imports (the files' existing style);
  new complexity carries targeted noqa like the P33/P35
  routes; both touched frontend files parse (`node --check`).

## Honest leftovers

- Eval usage is unreported, so reservations settle at zero:
  the budget gate bounds starts, but this spend does not
  accumulate into the global ledger (same as compare/team/
  debate/council). The account budget inside
  `stream_completion` still records actuals per leg.
- The run row now commits before model calls: a crash mid-run
  leaves a run row with an empty summary (previously no row);
  the claim records the failure, so a same-key replay answers
  the recorded failure, but the empty run still lists in the
  suite. Reconciling interrupted eval runs on restart is
  recorded for a later batch.
- An evaluate replay returns the proposal's current
  baseline/candidate gate: if the proposal was deliberately
  re-evaluated under a new intent since, an old-key replay
  shows the newer verdict (still no second spend).
- Two different proposals applied concurrently to the same
  prompt can still compute the same snapshot version number
  (no unique constraint on `prompt_versions`); each apply is
  exactly-once per proposal, but version numbering across
  proposals is not serialised — recorded, needs a constraint
  or a prompt-row claim in its own batch.
- Learn single-call surfaces (`/learn/outline`, `/learn/quiz`,
  …) were not re-opened in this batch — they are the largest
  remaining no-key/no-reservation family now; recorded for
  their own batch. Score-offline (no model call) still creates
  a duplicate run row on retry.
- A second tab deliberately starting the same evaluation is a
  new intent with its own key (P32 leftover stands; the
  per-proposal evaluate mutex still serialises evaluates);
  caps/budgets bound those runs.
- Live legs unexercised (no keys/devices): a real provider
  eval replayed after a lost response, Windows laptop
  behaviour, real-phone/laptop retest still Abhishek's.
- Carried: claim-holder-dies-after-naming-resource stays
  running (P32/P35); event-trigger/scheduler cap refusals
  retry next poll/tick (P28); mutation-lock table growth
  (P20); a timed-out sync handler's thread may still apply
  its effect (P22); tool-result filters guard user-role
  content only (P25); lease-takeover schedule/check-state
  races (P29); a resumed sub-workflow child does not resume
  its parent (P28); account budget estimate-then-record by
  recorded decision (P31).
