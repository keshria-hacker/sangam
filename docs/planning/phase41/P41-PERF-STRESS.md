# P41-PERF-STRESS — registry fsync storm, deferred startup, conditional polls, settle/merge races (Phase 41)

Branch `p41-perf`, base `7c43bccf` (Phase 40 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held (i18n catalogue untouched),
flagged decisions untouched, no push/packaging/merge. No route,
tool, table or Alembic change; OpenAPI byte-identical to base
(2,334 paths, canonical sha256
`19c27929bb17c93b0801fad4c34c2d1dd693c04b109efd8e5e2e5ec0c72c1786`,
the Phase 40 pin). Shared throttled VM; figures are interleaved
A/B medians (A = base tree, B = this branch, order alternated),
byte/count figures exact.

## 1. Cold start: 168 fsyncs before first paint, now 0

Profiling the lifespan found the real cold-start cost: the
extension registry persisted its state file on **every**
registration — ~84 registrations at startup, each an atomic write
with 2 fsyncs = **168 fsyncs** before the banner (cProfile:
`_save_state` 4.0 s of a 5.4 s profiled lifespan on this disk;
the interleaved wall saving below is smaller because this VM's
fsync is cheap — a Windows laptop disk/antivirus is where this
hurts, not claimed from these numbers).

- `_save_state` now skips the write when the persisted deltas are
  unchanged (snapshot tracked from load/last write). A real
  enable/disable still writes atomically with fsync immediately;
  84 registrations write **0** times. A corrupt/missing state
  file still forces the next save, healing the file.
- **Data-loss bug found by the same read:** the old delta filter
  pruned overrides whose manifest had not registered yet. Skill
  packs register after tools, so the boot's first registration
  silently dropped a disabled pack's override from memory and
  disk — it came back enabled. Unregistered overrides are kept.
- Corrupt-state sweep: non-boolean state values are dropped
  (`bool("false")` is `True` — a hand-edited value used to flip
  an extension ON); non-object/torn JSON still degrades to
  defaults with a warning.

## 2. Cold start: last heavy splits + deferred startup

P40 honestly declined splitting the lifespan-loaded set because
the compile would only move into the lifespan. This batch moves
the lifespan work itself:

- Table splits (P38/P39/P40 precedent, definitions unchanged,
  heavy modules re-export the identical classes, both
  registration lists name the light modules): `workflows`
  (266 KB, 1 table) → `workflow_models`; `kb_sync` (54 KB, 2) →
  `kb_sync_models`; `crew` (52 KB, 1) → `crew_models`;
  `calendar_events` (50 KB, 2) → `calendar_models`;
  `durable_tasks` (22 KB, 1) → `durable_task_models`;
  `mcp_catalogue` (17 KB, 1) → `mcp_catalogue_models`;
  `typed_decisions` (40 KB, 1) → `typed_decision_models` (it
  reached startup only transitively via crew→code_agent; without
  the split `decision_records` would have left startup metadata).
  Chat's watched-folder scope imports `kb_sync` at call time.
  `kb_sync_models` also joins `database._register_models` (the
  watched tables were registered only via `backend.api` before).
- **Deferred startup:** the MCP connect, workflow/trigger
  scheduler loops (opt-in, sleep 30 s first), the four crash
  reconciles, and the calendar (60 s) / watched-folder (60 s)
  loops run in one background task created before the lifespan
  yield — heavy imports compile in a thread, then MCP connects,
  reconciles run, loops start. Every step keeps its own
  best-effort warning. `TEST_MODE=1` and
  `SANGAM_DEFERRED_STARTUP=0` keep the old inline order
  (deterministic suite / kill switch). Eager route floor
  unchanged (37 shared / 0 public); lazy kill switch
  `SANGAM_LAZY_ROUTES=0` still registers 1,260 + 17 / 184 tables.
- **Deferred at import** (pinned in a fresh subprocess; core
  traffic — settings/notifications/features/chats/projects —
  loads none of them): the seven heavy modules plus `code_agent`
  (159 KB) and `run_history` transitively — **672,619 B** of
  source; the seven light modules total **20,151 B**. Backend
  modules at import 194 → 183. `document` (56 KB) stays eager
  via chats/file-preview + the `backend.api` patch surface.
- **Measured import** (15 interleaved pairs, `backend.main` +
  `create_app`, TEST_MODE): CPU median **1.628 → 1.633 s**
  (flat — cached bytecode makes the deferred compile cheap on
  this VM; not claimed as a saving), **peak RSS median
  103.5 → 102.0 MB (−1.5 MB)**, B lower in 15 of 15.
- **Measured lifespan-to-yield** (11 interleaved pairs,
  production order, lazy preload + first-chat warm off both
  ways): wall median **0.444 → 0.395 s (−0.049 s, −11%)**, B
  lower in 10 of 11; CPU **0.439 → 0.393 s**, B lower in 11 of
  11; **fsyncs to yield 168 → 0**. The deferred work itself
  finishes a median 0.159 s after yield. Peak RSS after the
  deferred task completes is higher on B (119.0 vs 116.1 MB —
  the heavy modules are loaded by then, plus code-graph warm;
  the saving is startup-to-ready and import RSS, not steady
  state).

## 3. Mobile latency: three more conditional polls

P40 pattern (`conditional_json`, `X-Sangam-If-None-Match`, 304
with `ETag` + `Cache-Control: private, no-cache`, plain dict for
direct callers):

- `GET /runs/live` (Runs tab, 5 s fallback poll) — unchanged
  live list is 304/0 B; the frontend keeps its snapshot and
  still renders (announce diff is a no-op).
- `GET /media-jobs/{id}` (studio watcher, 2 s) — unchanged job
  state (result_json can be large) is 304/0 B.
- `GET /teams/{id}/monitor` (5 s) — unchanged rows are 304/0 B
  and the table is not re-rendered.
- `/ops/resources` (15 s) deliberately not conditional: CPU%
  changes every poll, an ETag would never match.
- First load unchanged: **452,365 B gz** both trees by the same
  static-graph method (44 graph modules; the poll wiring lives
  in lazy files), under the unchanged 455,000 budget.

## 4. Stress: exactly-once settle, bounded fan-out, crew merge

- **Media-job terminal writes** (P40 leftover): succeeded /
  failed / cancelled / awaiting_approval were unconditional ORM
  commits — a cancel or second executor settling first was
  clobbered by the last committer, and a cancel flag landing
  after the executor's last check still ended `succeeded`. Now
  one conditional UPDATE on still-`running` (`_settle_media_job`)
  with the cancel flag re-checked at settle: a flagged job
  settles `cancelled` with completed work kept (D-R4), exactly
  one writer wins, the loser leaves the winner's state
  untouched, RunStore mirror only on a win. Generation progress
  mirrors are conditional on still-running too. The remaining
  window is a cancel arriving after the settle UPDATE itself —
  the job is terminal then and answers 409, honestly stated.
- **Pipeline bounds + corrupt sweep:** stage fan-out bounded
  (≤50 stages, each an object, name/action ≤100 chars — the
  200k-char cap alone allowed ~2,000 tiny engine stages);
  a corrupt stored pipeline (stages not a list of objects) or a
  torn `pipeline_state.stages` fails the job with a named error
  instead of IndexError/stranding it running.
- **Crew `save_workers` merge** (P38/P39/P40 leftover): the
  executor (progress) and review notes (append-only) raced
  last-writer-wins on `workers_json`. Now read-merge-write with
  a conditional UPDATE on the exact JSON read and bounded
  re-merge: append-only lists (review_notes / review_reruns /
  previous_results) union deduped, a terminal status never
  regresses (result/error/diff ride with it), tokens/cost take
  the max, current-only workers are kept. Executor progress
  saves route through the same merge. Corrupt `workers_json`
  non-dict entries are filtered instead of crashing consumers.

## 5. Evidence

- New `tests/test_p41_perf_stress.py`: **13 passed** —
  fresh-subprocess deferral + core-traffic exclusion, split
  identity + registration-list pins, OpenAPI byte-identical +
  184 tables, eager kill switch, deferred startup after yield
  (production order subprocess), registry zero-write
  registration + immediate persist on change, unregistered
  override preservation, corrupt state degradation, conditional
  frontend wiring, conditional endpoints 200 → 304 → changed-200
  (media job + runs/live, plain-dict direct call preserved),
  media settle exactly-once + settle-time cancel, pipeline
  bounds + corrupt stored pipeline, crew merge (pure rule +
  concurrent writers + corrupt workers).
- Neighbours: P40 perf + P41 **23 passed**; extensions +
  extension contract + wb_startup **57 passed**; P27–P39 perf +
  wb_startup + extensions + crew mode **221 passed, 1 failed** —
  the P27 registration pin naming `durable_tasks`, rolled to
  `durable_task_models` (P39/P40 precedent) and re-proven.
  Domain neighbours (kb_sync, calendar, workflows, media jobs,
  team mailbox, typed decisions, P27, P41): **111 passed,
  10 failed** — 9 reproduce identically at base `7c43bccf` in
  this environment (kb_sync embedding fixture, typed-decision
  local engine), and the tenth was a real merge bug this batch
  introduced (rerun tokens kept the old run's max), fixed by
  scoping the max to one `run_id` and re-proven standalone
  with the P41 crew test (**2 passed**).
- Ruff: new light modules + new test file clean; unused table
  imports removed from the split heavy modules (42 F401s);
  touched route files gain only complexity-count findings from
  the new branches. Registry TID252 is pre-existing.
  `node --check` clean on touched JS.
  `scripts/count_docs_numbers.py --check-arch` exit 0 (111 route
  modules, 184 tables, 619 test files).
- No browser probe in this batch (subagent has no live
  browser): conditional polls and deferred startup are pinned
  statically/unit/subprocess; real desktop/phone retest is the
  milestone's and Abhishek's. Mobile latency is not claimed
  perfect from these numbers.

## 6. Honest leftovers

- Deferred compile/work moves to just after first paint, not
  eliminated; MCP tools and crash-reconcile marks land a median
  ~0.16 s after yield on this VM instead of before it — a chat
  sent in that window could miss an MCP tool, and a stale
  `running` row can be seen briefly. Kill switch restores the
  inline order.
- Import CPU is flat on this VM (bytecode cache); the measured
  wins are fsync count, lifespan-to-yield, import RSS and
  module count. Cold-cache / Windows numbers are Abhishek's
  laptop retest, not claimed here.
- Hunt/podcast in-process claims (P40 leftover) unchanged;
  multi-process deployment could still interleave.
- Crew rerun synthesis/token totals are still read-modify-write
  (workers themselves merge now); a concurrent rerun + note
  could lose token accounting, not worker state.
- Request-count reduction via `max-age`/SWR still needs a
  coordinator decision (WB-STARTUP stale-module window); lazy
  i18n catalogue still held with the language gate.
- Team-monitor conditional path is wired identically to
  runs/media but endpoint-level 304 test covers media job +
  runs/live; monitor is pinned by frontend wiring + shared
  helper.
