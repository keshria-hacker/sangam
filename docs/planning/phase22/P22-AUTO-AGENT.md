# P22-AUTO-AGENT — automation + agent reliability hunt (Phase 22)

Branch `phase22/auto`, base `807fb3b5`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/
white-box/black-box. No new routes/tools/tables; two new columns on
`automations` (Alembic 65 → 66, head `p22auto1a2b3`, mirrored in the
model and `database._add_missing_columns`; ARCHITECTURE updated).
Email still has NO agent send tool (pinned in the new suite);
AI-drafted automations still never auto-activate; delete / publish /
spend still wait for approval. P21/P20 records were read first;
nothing below repeats their fixes — the first two items close their
named leftovers.

Failing-first: `tests/test_p22_auto_agent.py` (9 tests; 8 failed
pre-fix, the email guard passed).

## Findings fixed

- **Automation overlap guard is now multi-process-safe (P21
  leftover).** The in-process set could not see a second Sangam
  process sharing the database. A durable lease on the automation
  row (`running_token` + `running_since` heartbeat) is claimed with
  one conditional UPDATE — free, or heartbeat older than the 180 s
  TTL (crashed/hung holder, taken over) — renewed every 45 s on its
  own session while the run executes, and released only by its own
  token, so a replaced run never erases its successor's lease. A
  fresh foreign lease refuses honestly (`already_running`, no
  history row, foreign lease untouched); a locked database refuses
  rather than duplicates; no row / no lease columns falls back to
  the in-process guard exactly as before. Claim refusal commits
  instead of rolling back, so the caller's ORM row is not expired
  into a MissingGreenlet.
- **Approval decision claimed as the gate timed out was skipped
  (P21 leftover).** The decide endpoint claims the durable row
  before waking the gate; if the wait timed out in that window the
  run reported a timeout and skipped the approved call while the
  record said approved. One shared waiter (`await_approval_gate`,
  now used by the main tool gate, wait_timer, diary_write and
  ask_user) honours a decision already on the gate, and if its
  timeout transition loses the row to a recorded decision, honours
  that decision and its edit instead. Genuine timeouts still record
  `timeout` and skip; cancellation still propagates and records
  `cancelled` where it did before.
- **Sync read-only handler timeout was retried while its thread
  still ran.** The retry loop re-entered the same handler
  concurrently with itself (duplicate spend/effects from a
  supposedly read-only call). An executor timeout of a sync handler
  whose thread is still running is now marked and never retried;
  async handlers (cancelled cleanly) and handler-raised
  `TimeoutError` keep the bounded retry.
- **Identical creates split across planned dependency groups each
  ran.** Create-dedupe (P15) only saw one `execute_multiple` batch;
  `execute_planned` now shares one dedupe memory across its groups,
  so the weaker model repeating itself anywhere in the batch still
  creates once. A failed first create still lets the duplicate run
  for real.
- **Enum repair guessed between ambiguous options.** Two options
  normalising identically (`in-progress` vs `in_progress`) silently
  picked the first; repair now leaves the value for validation to
  reject honestly. Unambiguous spellings still repair.

## Evidence

- New file: 9 passed. Pre-fix: 8 failed / 1 passed (email guard).
- Isolated (`run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/s22-auto`): new + P17–P21 auto/agent +
  agent-behaviour cluster + alembic chain **95 passed**; deep-agent
  core + P3-29 automation integrations + P3-72 ambient + P7-10
  programmable automations + P18 plan **69 passed**.
- Ruff: new test/migration files clean; touched backend files carry
  the pre-existing backlog pattern only (lazy SQLAlchemy imports as
  elsewhere in those modules; stdlib imports moved to module top).

## Honest leftovers

- Lease heartbeat needs a session bind; without one the 180 s TTL
  bounds a long run's protection (a duplicate could take over after
  the TTL). All real callers pass a bound session.
- A process killed mid-run leaves its lease until the TTL expires
  (≤180 s) — refused runs in that window say already-running, which
  is honest but waits out the TTL.
- ask_user answered through the durable row in the timeout window
  recovers the recorded answers JSON as the answer text rather than
  the live path's formatted instruction.
- Live legs unexercised (no keys/devices): two real Sangam
  processes racing one database, real provider streams.
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect — now never retried,
  but the thread itself cannot be stopped.
