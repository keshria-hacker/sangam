# P19-AUTO-AGENT — automation + agent-live reliability hunt (Phase 19)

Branch `phase19/auto`, base `cf2ca44a`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/
white-box/black-box. No new routes/tools/tables; two partial unique
indexes + one Alembic revision mirror. Email still has NO agent send
tool; AI-drafted automations still never auto-activate; delete /
publish / spend still wait for approval.

Failing-first: `tests/test_p19_auto_agent.py` (10 tests; 9 failed
pre-fix, the stored-deny test passed only by timing out — its
assertion was strengthened to "nothing parked in the tray", which
fails pre-fix by construction).

## Findings fixed

- **Workflow idempotency check-then-insert (recorded leftover since
  P16) — closed without breaking resume-scope reuse.** A partial
  unique index on `(workflow_id, idempotency_key)` covers exactly
  the dedupe-eligible rows (pending/running/paused/awaiting_input/
  succeeded/succeeded_with_errors/failed, non-empty key). Excluded
  by predicate: `sangam-resume-scope:` keys (every resume of one
  logical run deliberately reuses the inherited scope) and
  cancelled/interrupted rows (a retry after those is a genuine new
  attempt and frees the key). Both insert paths
  (`run_workflow_row`, route `_queue_background_run`) catch the
  losing `IntegrityError`, roll back, and return the winner's run —
  no duplicate execution, no 500. Lookup is one shared helper
  (`_existing_idempotent_run`, oldest first, pending included).
  Existing databases get the indexes from `ensure_perf_indexes`,
  each in a guarded savepoint: a legacy database already holding
  duplicate eligible rows keeps starting (check-then-insert remains
  the fallback there) instead of failing startup on history it
  cannot rewrite. Alembic revision `p19auto1a2b3` mirrors both
  indexes (chain equivalence test green).
- **Reserved idempotency namespaces.** A user-supplied key starting
  `sangam-resume-scope:` impersonated a resume's inherited intent
  scope and escaped uniqueness; a `sched:` key collided with a
  scheduler slot. The run route refuses both (422); an empty/
  whitespace key is no key.
- **Scheduler failure finalised an unrelated run.** When a scheduled
  run raised before creating its row (e.g. corrupt definition), the
  failure path picked ANY running run of the workflow and marked it
  failed — a concurrent manual run included. It now matches only
  this slot's idempotency key.
- **One live resume per parent.** Double-click / second-tab resume
  of one paused run created two live resumed runs executing the
  remaining steps twice. `create_resumed_run_row` refuses while a
  live (pending/running/paused/awaiting_input) resume child exists,
  with a plain-language message naming that run; a second partial
  unique index on `replay_of` (resume-scope rows, live statuses)
  enforces it under concurrency. A settled resume frees the parent.
- **Chat approval gate ignored stored `deny_always`.** It honoured
  `allow_always` but asked anyway on a saved denial, so one Allow
  click overrode the user's "never" for delete/publish/spend tools.
  Saved denial now denies without parking anything in the tray. A
  malformed/non-finite/non-positive `SANGAM_CHAT_APPROVAL_TIMEOUT_S`
  no longer crashes or unbounds the gate (falls back to 120 s,
  capped at 3600 s).
- **Planned executor collapsed duplicate call ids.** A weaker model
  reusing one id for different calls (or omitting ids) hit the
  planner's duplicate-id refusal / id-keyed result map. Calls now
  plan under synthetic per-position ids and map back by position —
  every call executes exactly once, results in input order; a
  `reads` edge naming a duplicated id binds to its first
  occurrence, unknown reads are still refused by the planner.
  `_active_tasks` is keyed by task identity, not call id, so
  `cancel_all()` cannot miss a live task or deregister another
  batch's.
- **`ok=False` counted as success.** The executor's handler-error
  check looked only for an `error` key (P18 fixed the undo
  descriptor, not this): an `ok=False` result reported success and
  an identical duplicate create was suppressed as "deduplicated"
  instead of retried. `ok=False` is now an error result.
- **Provider usage bounds.** Negative/boolean/non-finite token
  counts were accepted into cost accounting; such usage is now
  unknown (None), never fabricated into the ledger.

## Evidence

- New file: 10 passed.
- Neighbours P10–P18 auto/agent + permission matrix: 92 passed with
  13 scratch-disk ("database or disk is full") failures, the three
  affected files re-run standalone green (33 passed) — split-run
  artifact, not genuine.
- Alembic chain + P9/P10 agent-live + run guardrails: 130 passed.
- Ruff: new files clean; touched backend files 283 findings vs 285
  at base (backlog pre-existing, none added).

## Honest leftovers

- A legacy database with pre-existing duplicate eligible
  idempotency rows does not get the unique index (guarded startup);
  check-then-insert remains its fallback until those rows settle.
- Live legs unexercised (no keys/devices): real provider usage
  shapes, real concurrent HTTP clients against a running server.
- Sync tool handlers run in a thread pool: a timeout reports the
  call timed out while the thread may still apply its effect
  (read-only retries only; mutating tools are never retried).
