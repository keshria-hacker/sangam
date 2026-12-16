# P34-PERF-STRESS — lazy slice 10, audit/KV stress siblings (Phase 34)

Branch `p34-perf`, base `552c7cc7` (Phase 33 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched; cold-open quality preserved — the launcher
still waits patiently and opens the browser itself, calm banner
unchanged, and startup-to-ready is what got faster). Shared
throttled VM; CPU figures are interleaved A/B medians, byte and
count figures exact.

## 1. Cold start: lazy registration extended to 98 modules

**4 more modules (51 routes: 50 shared + 1 public)** — fit (31) +
models (2), run_memory (5) + runs (12 shared + 1 public WS).
Totals: **98 modules / 1,220 routes lazy, eager shared routes at
import 147 → 97, eager public 2 → 1, skills router 18 unchanged.**

Their recorded eager reasons were re-checked rather than assumed:

- **fit / run_memory** were kept eager because eager
  `GET /models/{provider}` / `GET /runs/{run_id}` would shadow
  their literals (`/models/hardware`, `/runs/approaches`, …) if
  they appended late. P33 recorded that moving the shadowers too
  "still shadows when the bare collection loads first" — true
  only if load order is left to chance. Each pair now moves
  together and the sibling imports the literal module at top
  level (`models_routes` → `fit_routes`, `runs_routes` →
  `run_memory_routes`), so registration order is
  dependency-driven on **every** load path: lazy prefix (shared
  `models`/`runs` prefixes co-load the pair, literal first),
  `backend.api.__getattr__` (`get_models`/`record_run` first),
  or a direct import. `LAZY_DEPENDENCIES` +
  `dependency_order()` in `lazy_routes.py` model the guarantee
  for the no-shadow proofs (list and reversed order, each
  dependency-respecting, both routers + protocol routers).
- **models / runs** were "startup fetch / live polling". The
  model picker and the approval-strip WS do fetch soon after
  first paint — but that is after startup-to-ready, the
  background preload thread loads both pairs meanwhile, and a
  first hit before preload finishes pays one import in the
  threadpool, not a blocked event loop. Deferring them is
  exactly the startup saving; nothing at first paint blocks on
  registration.
- **projects** was checked and stays eager honestly: no startup
  caller fetches `/projects`, but eager chats/chat_stream import
  six helpers from it (project context/excerpt/memory, owned/
  lock) whose excerpt reader pulls a helper web too deep to
  move safely this slice. Recorded in `lazy_routes.py`.
- The pairs' table domains (`model_benchmarks`,
  `embedding_consistency`, `run_approaches`/`run_summaries`/
  `approach_reuses`, `run_file_snapshots`,
  `durable_conversations`) are now eager-imported by
  `backend.api`: metadata holds **184 tables at import**, pinned
  in a fresh subprocess, table set identical to base.

Kept eager, reasons re-verified: chats/chat-stream/media/projects
(first-paint core or eager helper importers), settings/features/
providers/notifications (startup fetches / badge poll),
media_jobs (eager helper importer in `tools.builtin`).

- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the four modules pre-imported before
  `backend.main`, B = lazy; same tree both ways): A 2.242/2.226/
  2.042/2.238/2.437/2.119/2.247 s vs B 2.021/2.302/2.049/2.117/
  2.159/2.044/2.012 s — **median 2.238 → 2.049 s (−0.189 s,
  −8.4%)**, B lower in 6 of 7 pairs; **peak RSS median
  113.1 → 111.0 MB (−2.1 MB)**, B lower in 7 of 7. The saving
  is startup-to-ready; total registration CPU moves to the
  background preload thread and is not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,307,799 bytes,
  sha256 `0c3178d1127de338313d524de63a78d01ca07497b683a0785dd06ebcf172436a`
  both ways). Route set identical (1,260 shared + 17 public +
  45 skills + 7 gateway + 3 Ollama + 2 Gemini + 2 MCP; eager
  kill switch verified in a fresh subprocess). No shadowing on
  any router in mount order, either lazy order
  (dependency-respecting; 1,342 served routes). First-hit real
  requests in a fresh subprocess: core traffic
  (settings/projects/notifications/features) loads none of the
  four; `backend.api.get_models` accessed first still registers
  fit literals before `/models/{provider}` (and runs likewise);
  first hits reach the real handlers (401s).

## 2. Stress: sliced-JSON and KV race/corrupt siblings

The P33 family (persisted JSON capped by slicing the serialised
string) had two siblings left, one of them in a shared writer:

- **`audit_row` poc_reference** (`security_guardrails.py`): the
  shared writer sliced every reference to 2,000 chars. Browser
  routes write it as JSON (results list, barrier/judge/replay
  dicts) and the barrier/judge endpoints parse it back — a long
  browser run's record was invalid JSON and silently degraded
  to the human-summary fallback / "unparseable record". The
  writer now shrinks JSON values via `dumps_bounded_list` /
  `dumps_bounded_value` (valid JSON, same cap); a non-JSON
  human reference keeps the plain slice it always had.
- **Ambient question answers**: `json.dumps({"answers": …})[:2000]`
  into the approval reason — long free-text answers stored
  invalid JSON. Now `dumps_bounded_value(..., 2000)`.

Artifact-KV siblings (bounded inputs / corrupt blobs / write
races):

- **Corrupt blob**: `decode_value` was a bare `json.loads`, so
  one corrupt/hand-edited `value_json` 500d list/get/batch for
  the whole artifact (the conn2 bindings reader already
  degraded). It now reads as `None` (also a legitimate stored
  value; the next set heals the row), deep nesting included.
- **Write race**: KV set/batch and the conn2 MCP-bind do
  check-then-write (totals/key-count caps, bindings
  read-modify-write) across await points — two concurrent
  writers could both pass the cap check, lose a binding, or
  collide on the `(artifact_id, key)` unique index as a 500.
  A per-artifact in-process write lock
  (`backend.artifact_kv.artifact_kv_write_lock`, settings_blob
  precedent) now serialises set/delete/clear/batch and bind,
  taken before reading totals/bindings. Single-process scope,
  as recorded there.

## Evidence

- New `tests/test_p34_perf_stress.py` 14 tests: lazy set 98 +
  prefix coverage on both mounts, pair load order, core-traffic
  exclusion, cross-router no-shadow in mount order list +
  reversed (dependency-respecting, 1,342 served), OpenAPI 2,334
  paths + 184 tables, fresh-subprocess first-hit + pair order
  via `__getattr__` first, eager kill switch, concurrent
  first-hit exactly-once, audit poc_reference bounded-valid
  (list/dict/non-JSON/short), ambient bounded + text pins, KV
  corrupt decode, KV lock serialisation + per-artifact scope,
  route lock wiring pins.
- P28–P33/Q3 pins updated with reasons: lazy totals 94 → 98
  modules, shared lazy routes 1,113 → 1,163, eager shared
  147 → 97 (96 with methods), eager public 2 → 1; their
  no-shadow simulations now run dependency-respecting orders.
- Neighbours isolated (`--scratch-dir /dev/shm/p34perf`): new
  14 passed; P27–P33 perf + Q3 **88 passed, 8 failed** — all
  this batch's own pin updates (models/runs-live left the
  core-traffic lists, runs joined the public-route exception
  set, tool-journal co-loads the runs pair), fixed; then the
  8 fixed pins + artifact-KV/conn2/ambient/browser-judge/
  models/runs neighbours **129 passed**; new + P33 +
  docs-drift re-run passed (docs-drift milestone shape
  pointers stay at Phase 33 close per batch scope — RESUME/
  ARCHITECTURE untouched, coordinator consolidates).
- Ruff: new test file clean; touched backend set lazy_routes
  0→0, api.py 13→12, artifact_kv 0→0, ambient 0→0,
  security_guardrails 20→20, models 26→26, runs 33→33,
  artifact_kv_routes 11→12 and conn2 24→25 (one TID252 each
  for the new lock import name, same class as every existing
  relative import in those files).
- Arch gate `count_docs_numbers.py --check-arch` exit 0
  (111 route modules, 184 tables, 1,329 endpoint rows).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; real-browser
  model-picker/runs clicks are for the milestone tabs/smoke run.
- projects (27 routes) stays eager for the helper-web reason
  above; the remaining 97 eager shared routes are first-paint
  core, startup-fetched, or helper-bound as recorded. Total
  registration CPU is deferred to the background thread, not
  eliminated.
- Existing audit rows already holding sliced invalid JSON stay
  as they are; readers degrade as before. A corrupt KV value
  reads as `None`, indistinguishable from a stored null.
- The KV lock is in-process (single-process server, the
  settings_blob precedent); it does not serialise writers in
  another process sharing the database.
