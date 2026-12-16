# P38-PERF-STRESS — table-split deferral, cancel-race siblings (Phase 38)

Branch `p38-perf`, base `b960da7f` (Phase 37 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched; cold-open quality preserved — the launcher
still waits patiently and opens the browser itself, calm banner
unchanged, and startup-to-ready is what got lighter). Shared
throttled VM; CPU figures are interleaved A/B medians, byte and
count figures exact.

## 1. Cold start: the 37-eager floor is real; split the next tables

The eager route set is still at its first-paint floor (37 shared:
chats/chat-stream core, settings/features/notifications startup
fetches; 102 lazy modules / 1,281 routes unchanged), so this batch
took the P37-named table splits. Verified first which candidates
are genuinely deferrable: `crew` (lifespan reconcile),
`calendar_events` (reminder loop + caldav top-level import) and
`kb_sync` (watched-folder poller) load in the lifespan anyway —
splitting them would only move the compile, so they are honestly
not split. The deferrable set (lazy routes, call-time importers
only):

- **email_inbox (55 KB, 4 tables) → `email_models`**,
  **team_pipeline (47 KB, 5) → `team_pipeline_models`**,
  **ledgers (44 KB, 4) → `ledger_models`**,
  **hunt_campaign (36 KB, 7) → `hunt_models`** — definitions
  unchanged, heavy modules re-export the identical classes,
  both registration lists (`backend.api`,
  `database._register_models`) name the light modules.
- **run_guardrails (85 KB, 6 tables) → `run_guardrail_models`**:
  deferring team_pipeline dropped its transitive top-level
  import of run_guardrails, which would have taken import-time
  metadata 184 → 178 tables (the old perf suites caught this:
  10 failures, all that invariant plus one registration pin).
  Its tables now register explicitly via the light module in
  both lists; **184 tables at import** restored, and the heavy
  module itself is deferred too. The P27 registration pin was
  rolled to `hunt_models`.
- **Deferred at import** (pinned in a fresh subprocess, core
  traffic loads none of them): `email_inbox`, `ledgers`,
  `hunt_campaign`, `team_pipeline`, `run_guardrails` — 268 KB of
  source. Eager shared/public routes unchanged at 37/0.
- **Measured** (15 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the deferred modules pre-imported
  before `backend.main` — the base registration cost, including
  run_guardrails via team_pipeline — B = deferred; same tree
  both ways): A median **1.946 s** vs B median **1.830 s
  (−0.116 s, −6.0%)**, B lower in 13 of 15 pairs; **peak RSS
  median 107.9 → 106.4 MB (−1.5 MB)**, B lower in 15 of 15.
  The saving is startup-to-ready; the deferred compile moves to
  first use / the background lazy-route preload and is not
  claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,317,253 bytes,
  sha256 `9e80d63056df9776f3569dda3fe2efc603d917b42a3d877293d805923e8de51a`
  both ways). Eager kill switch (`SANGAM_LAZY_ROUTES=0`) verified
  in a fresh subprocess (1,260 shared + 17 public, 184 tables).
  First-hit real requests: core traffic loads no deferred
  module; email/ledgers/hunt/team first hits reach the real
  handlers (401).

## 2. Stress: the P37-named cancel-race siblings are conditional

- **Crew cancel never persisted.** The route mutated the detached
  row `load_crew_for_user` returned (its own session, already
  closed) and committed the request session — a cancel that
  answered ok was silently lost and the crew ran to `done`
  (the running-crew cancel path had no persistence test).
  `cancel_crew` is now one conditional UPDATE
  (`running -> cancelling`, owner-scoped; loser answers 409 with
  the winning status, missing/foreign 404). Crew finalize is
  conditional on `running`/`cancelling` and a `cancelling` row
  finalizes as `cancelled` whatever the executor concluded (a
  late cancel was clobbered back to `done`); the coordinator
  run closes from the stored status. Reconcile is conditional
  per row, wins only counted.
- **Agent-run finish/cancel**: `finish_run` is one conditional
  UPDATE — a stored terminal status (the user's `cancelled`, an
  earlier finish, `denied`) is never clobbered by a late
  executor conclusion, while steps/tokens/cost still land;
  `interrupted` stays finishable as before. The cancel route is
  conditional on `running`/`interrupted` (409 for the state
  that won instead of clobbering `done`). Checkpoint writes are
  conditional on still-`running`; reconcile conditional per row.
- **Workflow finalize/cancel**: executor finalize (background,
  synchronous, and the corrupt-state fail path) is one
  conditional UPDATE from still-`running`, so a paused/awaiting
  cancel finalize can no longer be overwritten back to
  `paused`. A cancel flag still set at settle time (arrived
  after the executor's last stop check) now wins over the
  paused/awaiting conclusion instead of being cleared in
  `finally` and lost — completed outputs kept, waiting node
  reads pending. The paused/awaiting cancel route finalizes
  with a conditional UPDATE from the exact status read; the
  cancelled event + notification land only for the winner,
  atomically. Reconcile conditional per row.
- **Background turns**: the pump claim is a conditional
  `queued -> running` UPDATE in the same transaction as the
  user message — a queued-cancel that won first means no
  message appended and no model spend (the old check-then-write
  ran a cancelled turn anyway). Queued cancel is conditional
  and falls through to the running-task cancel if the claim
  won. Done-write is conditional on `running` (reply insert
  rolls back if cancel finalized first); `_finish_turn` and
  reconcile are conditional on the exact status read. Steer
  append is conditional on the exact queue read with a bounded
  3-attempt re-read retry, and drain is exact-queue
  conditional — concurrent steers/drains no longer lose a
  message. Bounds were already in place (steer ≤20 × 4,000
  chars, queue ≤10/chat, list limit 50) and are unchanged.

## Evidence

- New `tests/test_p38_perf_stress.py` 9 tests: fresh-subprocess
  deferral + core-traffic exclusion + first-hit, split-table
  identity + registration-list pins, OpenAPI byte-identical
  hash + 184 tables, eager kill switch, crew
  cancel-persists/finalize-honours-it, agent-run
  terminal-never-clobbered + checkpoint-after-cancel,
  workflow late-cancel-wins-over-paused + exactly-once
  finalize, background-turn claim/cancel exactly-once + drain,
  conditional-wiring source pins.
- Neighbours isolated (`--scratch-dir /dev/shm/s38perf`): new +
  P27/P29–P37 perf + Q3 **144 passed** (P28 perf passed in the
  first neighbour run, 134 passed with the 10 invariant
  failures the run_guardrails split then fixed); domain
  neighbours (crew, chat-depth, workflows ×2, email, ledgers,
  hunt, team-pipeline, run-guardrails, opt5 runs) **264
  passed**. Arch gate `count_docs_numbers.py --check-arch`
  exit 0 (111 route modules, 184 tables, 1,329 endpoint rows).
- Ruff: new test file + 5 light model modules clean; every
  touched backend file at or below its base error count
  (crew 0, hunt/team 0, chat_depth 14 = base, workflows
  131 < 132, run_history 0 < 1, run_guardrails 39 < 40,
  api 11 = base, database 17 = base, routes = base).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; real-browser
  email/ledgers/hunt/team clicks are for the milestone
  tabs/smoke run. Windows cold-open path unchanged (launcher
  waits, browser auto-opens, plain progress).
- Deferred compile is moved to first use / background preload,
  not eliminated. Remaining eager domain modules load in the
  lifespan (crew/calendar/kb_sync/workflows) or are smaller
  table splits (distribution 18 KB, life_data 9 KB, budgets —
  llm call-time imports, model_fit via local_engines); the
  next slice, if startup needs one, is those.
- Crew `save_workers` progress writes are still
  last-writer-wins on `workers_json` (status is never clobbered
  — SQLAlchemy updates only dirty columns — but two concurrent
  worker-list snapshots could overwrite each other); a merge
  rule needs a design call, not a conditional. The conditional
  transitions are single-process/SQLite scope as elsewhere.
