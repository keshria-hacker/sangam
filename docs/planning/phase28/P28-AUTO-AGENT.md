# P28-AUTO-AGENT — automation/agent reliability hunt (Phase 28)

Branch `p28-auto`, base `0243ff00` (Phase 27 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging. No new routes/tools/tables/Alembic; no frontend
change, so the first-load budget is untouched (444,695 B gz).
Email still has NO agent send tool (pinned in the new suite);
AI-drafted automations still never auto-activate (the draft repair
below only makes a draft parse — it is still never saved or
activated); delete / publish / spend still wait for approval.
P27/P26 records were read first; nothing below repeats their fixes.

Failing-first: `tests/test_p28_auto_agent.py` (17 tests; 15 failed
pre-fix, the email-guard and same-key pins passed; the concurrency test forces
the race window open with a delayed first commit).

## Findings fixed

- **Daily-cap count+create atomicity (the P27 leftover, closed).**
  The count and the run creation were two steps, so concurrent
  runs could both pass the count and both spend. The insert now
  carries the count: `claim_workflow_run` issues one
  `INSERT ... SELECT ... WHERE (today's count) < cap`, decided by
  the database under its write lock (SQLite serialises writers and
  the 30 s busy timeout waits; a busy-snapshot loser rolls back and
  re-claims against the fresh count). On non-SQLite dialects the
  workflow row is locked `FOR UPDATE` first, serialising claimants
  inside the transaction. No schema change was needed. A lost
  claim raises `DailyCapReached` with today's real count; routes
  answer 429 for cap-reached and 422 for a broken cap setting
  (the webhook previously answered 429 for both).
- **Sibling entry paths bypassed the cap.** App Mode runs and bulk
  runs are new runs, yet neither checked `max_runs_per_day`; a
  sub-workflow step ran the child with no cap check and no run row
  at all (invisible spend, no history). All three now claim
  atomically under the cap. Bulk is honest about a mid-bulk cap:
  queued runs stand, the remainder returns as `refused` with the
  reason — never a fake-success count. The child run is a real,
  finalised run row (visible in history, `run_id` in the step
  output); a child needing human input leaves its awaiting row
  visible instead of vanishing. The manual route's own
  count-then-create copy also failed open on a stored invalid cap
  (`"5"`, 0, negative, `true`, over-range) where the sync path
  fails closed — one shared `daily_cap_from_definition` now
  governs every path. Resume/replay/rerun stay uncapped by design
  (the owner's explicit action on an existing run, P27); the
  devqa resume now follows that rule too instead of being capped
  by accident of sharing `run_workflow_row`.
- **Secret scrubbing siblings.** `license_key` / `activation_key` /
  `product_key` / `card_number` / `cvv` / `cvc` as keys and as
  labelled text forms rode into shared bundles, run
  history/exports and the approval tray. Ordinary values
  (`sort_key`, `theme`) stay readable, as before.
- **Windows file-step traps.** `CONIN$` / `CONOUT$` / `CLOCK$`,
  `COM0`/`LPT0` and the superscript `COM¹`-style device names, a
  space before the extension dot (`name .txt` — Windows strips it
  and stores a different name), and a name part over 255 *bytes*
  (multibyte names crashed raw on Linux) are now refused plainly,
  like the earlier reserved-name/trailing-dot traps.
- **Weaker-model AI drafting.** Nodes as an id-keyed object
  (`{"t": {"type": ...}}`) and edges as `[from, to]` pairs were
  refused outright; they are normalised, then full validation
  decides — still never saved, never activated.

## Evidence

- New file + P13 auto/agent neighbours: 26 passed (17 new).
  Pre-fix: 15 failed / 1 passed of the original 16.
- Neighbours (isolated, `--scratch-dir /dev/shm/p28auto`):
  P27 + P26 auto/agent, P11 auto/agent, security-redaction,
  phase3 workflows, workflow task controls: **95 passed**.
- Ruff: new test file and approval.py clean; touched backend
  files below their pre-existing backlog (workflows 136→135,
  workflows_routes 63→62).

## Honest leftovers

- Automation (non-workflow) lifetime/daily model caps still
  count-then-increment in Python (`total_runs` / `model_runs` /
  history count): two truly concurrent automation runs can both
  pass. Closing it needs the same conditional-claim treatment
  threaded through check/budget/baseline semantics — a schema-
  adjacent batch of its own, not guessed here.
- A sub-workflow child that pauses/awaits now leaves a resumable
  child row while the parent step fails; resuming the child does
  not resume the parent (stated in the step error, as before).
- Bulk/app runs still take no idempotency key (manual runs do);
  a double-submitted bulk queues twice, bounded by the cap.
- Event-trigger/scheduler cap refusals retry on the next poll/tick
  (the event is not consumed): no spend, and the run proceeds when
  the day rolls over, but a permanently broken cap retries forever
  until edited — history/notification say where to fix it.
- Live legs unexercised (no keys/devices): a real webhook caller
  racing the cap, a weak local model drafting, Postgres
  `FOR UPDATE` claim path (SQLite is the shipped database; the
  lock branch is code-reviewed, not live-verified).
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22); tool-result
  filters guard user-role content only (P25).
