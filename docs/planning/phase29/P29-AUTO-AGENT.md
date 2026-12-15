# P29-AUTO-AGENT — automation cap claims are atomic (Phase 29)

Branch `p29-auto`, base `c4fb1830` (Phase 28 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/white-box/black-box. No new routes/tools/tables/
Alembic; no frontend change, so the first-load budget is untouched.
Email still has NO agent send tool (pinned in the new suite);
AI-drafted automations still never auto-activate; delete / publish /
spend still wait for approval. This closes the Phase 28 leftover:
automation (non-workflow) lifetime/daily model caps counted then
incremented in Python.

Failing-first: `tests/test_p29_auto_agent.py` (21 tests; 13 failed
pre-fix — all four concurrent runs spent past a cap of 1 on each of
the three caps).

## Findings fixed

- **Atomic cap claims on the one shared execution path.** Manual
  run-now, the due-automation scheduler tick and trigger targets all
  funnel into `execute_automation` → `_execute_automation_once`, and
  the claim now lives there, so every entry path is covered. The
  run slot (`max_runs`) is claimed before the check/action with one
  conditional UPDATE (increment iff under the cap) committed with a
  `running` history row; the model slot (`max_model_runs` +
  `max_model_runs_per_day`) is claimed the same way at the moment
  the model really will be called (a missing model/task is still
  not spend, P18), flipping that history row to `model_invoked` in
  the same transaction so the daily window sees in-flight spend.
  Both daily conditions must hold or neither is consumed. SQLite
  serialises writers and a busy-snapshot loser rolls back and
  re-claims against the fresh count (the P28 workflow pattern); on
  other dialects the automation row is locked `FOR UPDATE` first.
  The lease (P21/P22) remains the first line against duplicates —
  the claim is the DB backstop when a lease is taken over after a
  stalled heartbeat, falls back, or another process shares the DB.
  A claim that cannot be decided while a cap is set fails closed
  with a plain message instead of spending past an unchecked cap;
  no durable row keeps the old in-process/Python fallback.
  Semantics preserved: baseline/unchanged, budget-blocked, capped,
  failed and completed executions each count exactly once toward
  `total_runs` as before (pre-claim broken-setting finishes bump
  the counter as a DB increment, not a read-modify-write); a failed
  model call keeps its claimed slot, so failures cannot bypass the
  cap by retrying; a cap refusal does not advance check state, so
  a pending change and the task text survive for the next run; the
  history timestamp moves to the model-claim moment, so a run
  claimed before midnight that spends after it counts against the
  day it spent in. Counters are mirrored onto the ORM object
  undirtied, so a final commit cannot write a stale claimed value
  over a concurrent run's later claim.
- **Invalid stored caps fail closed (siblings of the P26/P27
  rule).** A daily cap or per-run budget above the save-time
  maximum (10,000) silently never fired; a daily cap whose stored
  timezone is not a real zone silently moved the cap day to UTC.
  Both now refuse plainly before any model call, with where to fix
  it. Boolean `max_runs`/`max_model_runs` stays ignored (the P17
  pin: `true` is not a cap of one).
- **Budget/spend siblings.** `record_run_spend` accumulated the
  global budget ledger read-modify-write, so concurrent finished
  runs overwrote each other's spend and the ledger under-counted
  toward the cap; it is now a DB increment with busy retry, and
  non-finite/non-numeric amounts never enter the ledger. A stored
  hard-stop budget with an invalid (infinite/negative) cap or
  ledger never fired; it now fails closed (warn-only rows keep
  their chosen behaviour; NaN cannot be stored — SQLite writes
  NULL against the NOT NULL column). An inline trigger agent task
  skipped the global budget gate (only project scope was checked)
  and crashed raw on non-text task/model shapes; it now gets the
  same worst-case global check as automation agent runs and
  refuses plainly.
- **Windows traps considered:** no file names/paths are touched;
  the daily window still uses `ZoneInfo` names validated at save
  time (an invalid stored zone now fails closed instead of
  falling back), and SQLite file locking behaves the same — the
  busy timeout + re-claim covers a second Sangam process on the
  same database file.

## Evidence

- New file: 21 passed. Pre-fix: 13 failed / 9 passed of the
  original 22 (one case, a stored NaN budget cap, proved
  unstorable and was dropped).
- Ruff: new test file clean; touched backend files below their
  pre-existing backlog (automations 85→76, run_guardrails 43→40).
- Neighbours (isolated, `--scratch-dir /dev/shm/s29auto`):
  P28 + P27 + P26 + P22 + P21 auto/agent with the new file:
  104 passed. P17 + P11 auto/agent, P7-10 programmable
  automations, P8 chat2, P23 auto/agent, P3-3 guardrails,
  P3-71 cost: 191 passed.

## Honest leftovers

- The global budget gate is still estimate-then-record across
  *different* automations/runs: two concurrent runs can both pass
  the worst-case check before either records spend (the ledger
  itself no longer loses updates). Reserving an estimate and
  reconciling it afterwards is a schema-adjacent batch of its own.
- Under a lease takeover, schedule/check-state fields
  (`next_run`, `enabled`, `check_state_json`) can still race
  between the two runs' final commits; the caps and counters —
  the spend — cannot overshoot, and a pending change is preserved
  by whichever run records last only if it did not advance state.
  A crashed run leaves its `running` history row and claimed slot
  visible (conservative: the spend may have happened).
- Live legs unexercised (no keys/devices): a real provider call
  racing the cap, Postgres `FOR UPDATE` claim path (SQLite is the
  shipped database; the lock branch is code-reviewed, not
  live-verified), Windows laptop retest still Abhishek's.
- Carried: bulk/app workflow runs take no idempotency key (P28);
  event-trigger/scheduler cap refusals retry next poll/tick (P28);
  mutation-lock table growth (P20); a timed-out sync handler's
  thread may still apply its effect (P22); tool-result filters
  guard user-role content only (P25).
