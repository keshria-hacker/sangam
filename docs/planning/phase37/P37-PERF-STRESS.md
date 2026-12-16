# P37-PERF-STRESS — startup deferral beyond lazy routes, durable-task races (Phase 37)

Branch `p37-perf`, base `4ca884ad` (Phase 36 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched; cold-open quality preserved — the launcher
still waits patiently and opens the browser itself, calm banner
unchanged, and startup-to-ready is what got lighter). Shared
throttled VM; CPU figures are interleaved A/B medians, byte and
count figures exact.

## 1. Cold start: defer what table registration / re-exports dragged in

P36 left the eager route set at its first-paint floor (37 shared:
chats/chat-stream core, settings/features/notifications startup
fetches), so this batch took the other lever its record named —
modules compiled at import only because something needed their
tables or their package re-exports. Import profile at base
(`-X importtime`): `backend.everyday` was the largest single
self-time domain module, `backend.learn` pulled four submodules
plus `multimodal_rag`, and `backend.memory` pulled its whole
submodule web, all before the app could answer.

- **everyday (348 KB) → light `backend.habit_models`.** The module
  was eager in both registration lists (`backend.api`,
  `database._register_models`) solely for its two Habit tables;
  its only route module is lazy and its tool importers are
  call-time. The tables now live in `habit_models` (goal_models/
  media_store precedent, definitions unchanged) and `everyday`
  re-exports the identical classes, so importers/patch points are
  unchanged. Both registration lists name `habit_models`.
- **`backend.learn` / `backend.memory` package inits are lazy**
  (PEP 562, cached): public names resolve on first attribute
  access to the identical objects their owning submodules hold.
  Startup needs learn only for `pbl`/`progress` table registration
  and the extension manifest, and memory only for transcripts,
  the manifest, and the chat core's extract/retrieval imports.
  Memory's table-bearing submodules (entities/graph/log/
  observations/standing — 7 tables that the old eager package
  import registered as a side effect) now register explicitly in
  both lists; metadata still holds **184 tables at import**.
- **Deferred at import** (pinned in a fresh subprocess, core
  traffic loads none of them): `backend.everyday`,
  `learn.classmates/scenario/scoping/slides`, `multimodal_rag`
  (via scoping), `memory.benchmark/consolidation/
  consolidate_observations/extract_llm/pinned/visibility`.
  Eager shared/public routes unchanged at 37/0; lazy routes
  unchanged at 102 modules / 1,281 routes.
- **Measured** (15 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the deferred modules pre-imported before
  `backend.main`, B = deferred; same tree both ways): A median
  **2.254 s** vs B median **2.229 s (−0.025 s, −1.1%)**, B lower
  in 8 of 15 pairs — noisy at this size on the contended VM,
  claimed only as measured; **peak RSS median 108.7 → 107.7 MB
  (−1.0 MB)**, B lower in 15 of 15. The saving is
  startup-to-ready; the deferred compile moves to first use /
  the background lazy-route preload and is not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,313,913 bytes,
  sha256 `65a58eaae9fc10080c8aec00574f16261399941c3fc612ae5d5dc2bd5a1c5d11`
  both ways). No shadowing on any router in mount order, either
  lazy order (dependency-respecting; 1,342 served routes). Eager
  kill switch (`SANGAM_LAZY_ROUTES=0`) verified in a fresh
  subprocess (1,260 shared + 17 public, 184 tables). First-hit
  real requests: core traffic loads no deferred module; the
  everyday habits first hit reaches the real handler (401).

## 2. Stress: durable-task lifecycle transitions are conditional

Every transition in `backend/durable_tasks.py` was check-then-write
on the ORM object (the media-job P36 sibling, next subsystem):

- **Cancel vs complete**: cancel read `claimed`, the worker
  completed to `done`, cancel's write clobbered it to `cancelled`
  (and mirror: complete overwrote the user's `cancelled` to
  `done`, run linked). Both are now conditional on the exact
  status read; the loser answers False / the route's 409.
- **Double claim**: two workers could both read one queued task
  and both claim it, duplicating the spend (the module documented
  this caveat). `claim_task`/`claim_specific_task` are conditional
  on still-queued-and-due at write time; exactly one wins.
- **Double fail**: concurrent fail calls could count one failure
  twice and burn a retry attempt. Conditional on status `claimed`
  and the exact attempts count read.
- **Double retry** re-queues exactly once; **stale-claim
  reconcile** is conditional per row (a refreshed claim or a
  completion after the read is never clobbered, and only wins are
  counted); **document checkpoint** is conditional on the payload
  that was read, so a concurrent checkpoint is never silently
  overwritten (loser answers False → the route's 409).
- One helper (`_conditional_transition`) does the conditional
  UPDATE in the committing transaction and mirrors the local row
  object only on a win, so in-session callers never see a state
  the database does not hold. Corrupt-payload and bounds handling
  in this subsystem was already P33-hardened and is unchanged.

## Evidence

- New `tests/test_p37_perf_stress.py` 12 tests: fresh-subprocess
  deferral + core-traffic exclusion + first-hit/identity, lazy
  package `__all__` completeness/identity, habit light-module
  pins, OpenAPI byte-identical hash + 184 tables, cross-router
  no-shadow both lazy orders (1,342 served), eager kill switch,
  two-session race simulations (cancel↔complete both ways, double
  claim, double fail, double retry, checkpoint clobber),
  conditional-transition wiring pins, concurrent first access.
- Neighbours isolated (`--scratch-dir /dev/shm/p37perf`): new
  **12 passed**; P27–P36 perf + Q3 **132 passed**; durable
  (P3-21/P3-59) + learn/classroom + memory (batch4/plus/deep-chat)
  + everyday capability + wb-code whitebox **160 passed**; re-run
  after ruff fixes **21 passed**. Arch gate
  `count_docs_numbers.py --check-arch` exit 0 (111 route modules,
  184 tables, 1,329 endpoint rows).
- Ruff: new test file + `habit_models.py` + `durable_tasks.py`
  clean; touched backend files no worse than base (everyday
  17 = base after dropping its now-unused uuid/datetime imports,
  api 11, database 17, learn/memory inits 4 each — the
  pre-existing extension-registration import lines).

## Honest leftovers

- `tests/test_docs_routes_drift.py`: 2 passed, 1 failed —
  pre-existing at base (the pin still expects the Phase 35
  COMPLETE pointer in RESUME.md's head, which Phase 36 close
  superseded); a docs-batch seam, untouched here.
- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; real-browser
  everyday/learn/memory clicks are for the milestone tabs/smoke
  run. Windows cold-open path unchanged (launcher waits, browser
  auto-opens, plain progress).
- The CPU effect is small and noisy at this size (−1.1% median,
  8/15 pairs); the RSS effect is the consistent one (−1.0 MB,
  15/15). Deferred compile is moved to first use / background
  preload, not eliminated. Remaining eager domain modules
  (workflows/kb_sync load in the lifespan anyway; ledgers/
  distribution/life_data/email_inbox/hunt_campaign table splits)
  are the next candidates if startup needs another slice.
- Next conditional-transition siblings, same shape, not taken
  this batch: crew cancel, agent-run cancel, workflow
  paused/awaiting cancel finalize, background-turn queued cancel.
  The conditional transitions are single-process/SQLite scope as
  elsewhere.
