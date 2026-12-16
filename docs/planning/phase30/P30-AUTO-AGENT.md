# P30-AUTO-AGENT — budget reservations close estimate-then-record (Phase 30)

Branch `p30-auto`, base `7ae922bd` (Phase 29 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/white-box/black-box. One new table
(`budget_reservations`, 182 → 183; Alembic `p30auto1a2b3` on head
`p22auto1a2b3`), no new routes/tools, no frontend change, so the
first-load budget is untouched. Email still has NO agent send tool
(pinned in the new suite); AI-drafted automations still never
auto-activate; delete / publish / spend still wait for approval.
This closes the Phase 29 leftover: the global budget gate was
estimate-then-record across runs.

Failing-first: `tests/test_p30_auto_agent.py` (11 tests; the first
9 all failed pre-fix, incl. two concurrent automations both
spending past a cap that fits one).

## Findings fixed

- **Atomic budget reservations on every run-budget entry path.**
  `reserve_budget` decides under the budget rows' write lock (the
  lock is the first statement, so no WAL snapshot predates a
  concurrent reservation; other dialects lock `FOR UPDATE`) and
  commits a reservation row holding the run's worst-case estimate
  before any model call. `settle_budget_reservations` replaces the
  estimate with actual usage at close, exactly once (status
  transition decides; a double finally/retry is a no-op).
  `check_budget` counts in-flight reservations as spent, so plain
  checks see concurrent worst cases too. Wired into: custom-agent
  run + delegate (agent + global scopes, second-scope denial
  releases the first), code-agent run + agent chat (global),
  automation agent runs (global, reserved before the model-cap
  claim so a budget refusal consumes no cap slot and preserves a
  pending check change), inline trigger tasks (project + global),
  crew start (workers × iterations estimate, payload token budget
  bounds it), crew decompose, and crew worker rerun.
  Warn-only budgets reserve but never refuse; no budget/no caps
  reserves nothing; an undecidable reservation against a capped
  budget fails closed plainly (the P29 claim rule). A crashed
  run's reservation stops counting after 24 h instead of blocking
  the budget forever, and settling after expiry still records the
  real spend exactly once. Budget list/get now expose
  `reserved_tokens`/`reserved_cost_usd` beside spent.
- **Spend-recording siblings.** Automation agent runs and inline
  trigger tasks checked the global budget but never recorded
  their spend into it — the ledger only ever saw other paths.
  Both now capture usage (`on_usage_detail`, signature-guarded
  for test fakes) and settle. Crew start checked with no estimate
  at all; crew worker reruns and crew decompose had no budget
  gate at all. All three now reserve/settle.
- **Duplicate budget rows.** No unique constraint on
  (user, scope, scope_id), so a create race can mint duplicates;
  the gate read one arbitrary row while spend landed on another.
  Now the tightest duplicate binds, reservations are taken on
  every duplicate, `record_run_spend` accumulates onto all of
  them, and `tightest_token_cap` takes the min across all.
- **Infinite caps at save time.** `cost_cap_usd: 1e999` (JSON
  infinity) passed `ge=0` and stored a hard stop that could never
  fire; budget and crew payload caps are now bounded. A
  non-finite estimate passed to `check_budget` crashed on
  `int(inf)`; it is now treated as unknown on that axis, matching
  `reserve_budget`.
- **Windows traps considered:** no file names/paths touched;
  reservation timestamps are UTC, expiry compares naive-UTC
  cutoffs like the daily-cap window; SQLite file locking (busy
  timeout + retry) covers a second Sangam process on the same
  database file.

## Evidence

- New file: 11 passed. Pre-fix: 9 failed / 0 passed of the first
  9 (concurrent automations both ran; trigger/automation spend
  never landed; no reservation API).
- Ruff: new test file + migration + crew routes clean; touched
  backend files at/below pre-existing backlog (one unused import
  of mine removed).
- Neighbours (isolated, `--scratch-dir /dev/shm/p30auto`):
  P29 auto/agent with the new file 31 passed; P28+P27 auto/agent
  in the same run as P26/P22/P21/P17 (83 passed, 14 disk-full
  artifacts on shared `/dev/shm`, re-run of those four files
  58 passed); P3-3 guardrails + P3-71 cost + agent-usage SSE
  115 passed; P3-16 crew + Alembic chain 18 passed.
- Shape pins updated for the new table: P27/P28/P29 perf-stress
  table asserts 182 → 183, ARCHITECTURE table inventory 183 +
  `budget_reservations` row.

## Honest leftovers

- The account budget (`budgets.py`, daily/monthly soft/hard caps
  on the chat/llm send path) is still estimate-then-record across
  concurrent calls. It is a separate system with a recorded
  fail-open decision (D-P73-7) and per-call ledger semantics;
  reserving there needs its own batch, not a silent behaviour
  change inside this one.
- Workflow AI steps and plain chat do not take run-budget
  reservations (workflows have their own atomic caps; chat is
  account-budget gated). The run-budget gate now covers every
  path that checked or recorded it before, plus crew
  rerun/decompose.
- A reservation taken just before a stream that is never iterated
  (client vanishes before first byte) or a `begin_run` failure
  after reserving is released only by the 24 h expiry — bounded,
  visible in the budget list as reserved, never silent spend.
- Actual usage unknown (provider reports none) settles as zero,
  releasing the hold without recording — same honesty as the old
  ledger (never fabricate spend); the worst case was still held
  for the run's duration.
- Live legs unexercised (no keys/devices): a real provider call
  racing the cap, Postgres `FOR UPDATE` reservation path (SQLite
  is the shipped database; the lock branch is code-reviewed, not
  live-verified), Windows laptop retest still Abhishek's.
- Carried: bulk/app workflow runs take no idempotency key (P28);
  event-trigger/scheduler cap refusals retry next poll/tick (P28);
  mutation-lock table growth (P20); a timed-out sync handler's
  thread may still apply its effect (P22); tool-result filters
  guard user-role content only (P25); lease-takeover
  schedule/check-state races (P29).
