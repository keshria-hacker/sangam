# P27-PERF-STRESS — lazy-route slice, quadratic diff, grouping (Phase 27)

Branch `p27-perf`, base `3f3b5b2d` (Phase 26 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic/
frontend change (first-load untouched). Shared machine with other
Phase 27 batches; CPU figures are interleaved A/B medians, byte
and count figures exact.

## 1. Cold start: a measured lazy-route slice lands

Profile first: `import backend.main` is breadth — 1,346 route
registrations, ~650 pydantic models, 182 tables, no hotspot
(cProfile agrees with Phases 21–26). The recorded lever was
lazy-route architecture, never attempted for destabilising risk.
This batch lands a bounded slice with the risks engineered out:

- **30 route modules (271 of 1,258 shared-router routes) register
  lazily**: devqa, eval/eval-suites/eval-depth, redteam,
  security-review, motion, figures, posters, diagrams,
  hunt-campaigns, quality-loop, output validation, decisions,
  ledgers, MCP catalogue, presets, suggestions, selfbuild,
  engineering, learnings, agent-runtime, evidence, review,
  budgets, declarative ext, context-efficiency, durable-tasks,
  automation-integrations, permissions. Selection rules: unique
  path prefixes nothing at first paint needs, no names
  re-exported through `backend.api`, no public routes, no
  top-level side effects beyond registration (AST-audited).
- **Mechanism** (`backend/lazy_routes.py`): an innermost ASGI
  middleware imports the owning module (threadpool + lock,
  exactly once) before routing, on both `/api` and `/api/v1`
  mounts; two-segment prefixes (`agent/runtime`,
  `memory/recall-with-mode`, `writing/first-reader`,
  `library/tool-catalog`, …) keep core traffic from triggering
  loads it does not use. Import failure propagates as a server
  error, never a silent 404. `SANGAM_LAZY_ROUTES=0` restores
  fully eager registration in the original import order.
- **Tables**: eight lazy route modules pull in domain modules
  defining tables nothing else imported at startup (the eval
  neighbour test caught `egress_events` missing from a
  `create_all` test DB). Table registration is not route
  registration: `backend.api` eager-imports those eight domain
  modules (~0.08 s CPU), so `Base.metadata` holds all **182
  tables at import** and any `create_all` is safe. The three
  modules also joined the `init_db`/`reset_db` registration
  lists (established lazy-import trap pattern).
- **First-click cost**: loading after FastAPI's included routers
  materialise makes the next request re-materialise them —
  measured 0.22–0.45 s CPU per first hit. So lifespan preloads
  every lazy module in the existing background warm thread and
  re-warms (`SANGAM_LAZY_PRELOAD=0` for pure on-demand; skipped
  in TEST_MODE). The saving is startup-to-ready; total
  registration CPU is unchanged and not claimed saved.
- **Measured** (5 interleaved pairs, order alternated, import
  CPU): lazy 3.29/3.21/3.42/3.26/3.40 s vs eager
  3.75/3.86/3.94/3.99/3.88 s — **median 3.29 vs 3.88 s
  (−0.60 s, −15%)**, lazy lower in every pair; peak RSS
  ~140.2 vs ~147.8 MB (−7.6 MB). Routes at import 987 vs 1,258;
  tables 182 both ways.
- **Identity**: OpenAPI generation force-loads all lazy modules
  first (the schema is cached, so this must precede first
  generation). Canonical sorted-key JSON is **byte-identical**
  to base (2,330 paths, sha256
  `33980a8f467c7c6abf0383123496c80aaed852454bead3cd784bcff305631a1c`
  both ways); raw key order differs only in that lazy paths
  sort after eager ones — the honest diff. Route set identical
  (1,258); a first-match simulation over every route's concrete
  path+method proves no route is shadowed in served order.
  Route-audit tests (`test_docs_routes_drift`,
  `test_route_hints`) now `ensure_all()` first, with the reason
  recorded — they under-counted by design otherwise.

## 2. Quadratic line diff (hang inside the caps)

`difflib.SequenceMatcher(autojunk=False)` on alternating edits:
**0.07 / 0.28 / 1.17 s CPU at 1k / 2k / 4k lines** (~4x per
doubling). Reachable inside existing caps: hunk review (1 MiB
snapshot ≈ 40k short lines → extrapolated >100 s on run detail;
the current file was also read whole however large it grew),
everyday text compare (10k-line cap → ~7 s), quality preview
(uncapped text within the body limit), agent write-file diff
(computed whole, truncated to 2,000 chars; previous file read
whole).

Fix: `backend/line_diff.py` — exact difflib for small inputs
(product ≤ 1M, so ordinary diffs/hunk ids/counts are
byte-identical), patience diff beyond (unique-line anchors +
LIS + recursion, work-budgeted, coarse-replace fallback).
Alternating 40k lines: **0.23 s CPU**; 20k: ~0.1 s. Fuzz-pinned:
opcodes always reconstruct the new text exactly, grouping
mirrors difflib, small inputs identical to difflib. Wired into
hunk review, write-file diff, everyday compare, quality
preview. Hunk current-file read capped at 8 MiB (existing
honest `too_large` state); write-file previous-file read capped
at 2 MiB for diffing. Artifact/track-changes diffs were already
capped at 1,500 lines and are untouched.

## 3. Memory grouping quadratic + corrupt-store leftovers

- `group_memories` scanned all pairs: **0.57 s CPU at 1,000
  memories, 2.55 s at 2,000**, on a consolidation job over the
  whole store. An inverted index over shared words of length
  ≥ 4 yields exactly the candidate pairs that can pass the
  Jaccard rule; unions unchanged (fuzz-pinned against brute
  force, including duplicate/empty contents).
- Design-system store (P26 fixed unparseable/non-dict): a dict
  without a usable `name` still 500'd critique/transform on
  `contract["name"]`, and the list endpoint 500'd on
  deeply-nested stored JSON (`RecursionError` uncaught) and
  handed wrong-shape entries to the UI. All three now degrade
  plainly (422 / skipped), healthy behaviour unchanged.

Checked and already covered (not repeated): user-regex bounds,
zip expansion, image pixel caps, sheet-rule quadratics, atomic
writes (backup manifest is in a fresh folder with cleanup;
hive writes are creation-only or already atomic), pickle/YAML
(only in security-PoC fixtures), pairwise temporal grouping in
retrieval (numpy/bitmask already).

## Evidence

- New `tests/test_p27_perf_stress.py` 10 tests: prefix coverage
  for every lazy route on both mounts + core-traffic exclusion,
  no-shadow first-match proof over all 1,258 routes, OpenAPI
  2,330 paths with lazy samples + 182 tables, first-hit 401-not-
  404 on both mounts, line-diff exactness/fuzz/speed, hunk
  large-alternating + current-file cap, grouping fuzz vs brute
  force, design-system corrupt shapes, lazy-set safety premises.
- Neighbours isolated (`--scratch-dir /dev/shm/p27perf`):
  P26/P25 perf + docs-drift + route-hints + P3-69 hunk +
  P27 new: **50 passed** in the combined run (its 6 failures
  are `test_p3_2_memory_upgrade` embedding-add failures that
  reproduce identically on base `3f3b5b2d` standalone — external
  connections disabled in the fixture; not this batch).
  Lazy-area suites (eval suites/depth, ledgers, presets, hunt,
  quality-loop, output validation, automation integrations,
  decisions, budgets): **201 passed, 1 failed** — the failure
  was the `egress_events` table trap above, fixed by the
  domain-module imports; eval-suites + P27 re-run **19 passed**.
  Batch11/P14/P24 perf/everyday/diagrams: **62 passed**.
  DevQA/security-review/learnings/figures/motion/selfbuild/
  redteam/durable/evidence/review/context-efficiency:
  **239 passed, 4 skipped**.
- Ruff: new files and new test clean; touched files carry only
  their pre-existing findings plus `api.py` import-block notes
  from the conditional lazy imports.

## Honest leftovers

- No browser probe (subagent has no live browser): lazy
  first-hit is pinned by TestClient (401-not-404, both mounts)
  and the no-shadow proof; real-browser tab clicks into lazy
  areas are for the milestone tabs/smoke run. Background
  preload should make them indistinguishable from eager.
- Cold start is still breadth-bound for the remaining 987
  eager routes; extending laziness to core-adjacent modules
  (chat/memory/models) would need first-paint traffic analysis
  and is not attempted. Total registration CPU is deferred to
  the background thread, not eliminated.
- Patience diff granularity coarsens on huge no-anchor
  segments (one replace block); added/removed counts there are
  truthful for the shown diff but can differ from difflib's.
  Hunk ids for files over ~1,000 lines can differ from the old
  algorithm's — a recorded decision on such a hunk reads as
  stale (409, reload) rather than splicing blind, by design.
- `test_p3_2_memory_upgrade` 6 failures pre-exist on base in
  this environment (embedding add reaching for the network);
  grouping tests in that file pass.
