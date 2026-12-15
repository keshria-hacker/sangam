# P29-PERF-STRESS — lazy re-exports, bounded artifact diff, corrupt scopes (Phase 29)

Branch `p29-perf`, base `c4fb1830` (Phase 28 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic/
frontend change (first-load untouched at 444,695 B gz < 455,000).
Shared machine with other Phase 29 batches; CPU figures are
interleaved A/B medians, byte and count figures exact.

## 1. Cold start: lazy registration extended to 72 modules

P28 landed 53 lazy modules (584 routes; 674 eager). The next
slice was blocked by the P27/P28 selection rule "no names
re-exported through `backend.api`": most remaining eager modules
have handler names on the facade. This batch removes that
blocker instead of working around it: the 80 re-exported names
from the new lazy modules resolve through a module-level
`__getattr__` (PEP 562) in `backend.api` that loads the owning
module (registering its routes) on first attribute access and
caches the name in globals. `backend.api.<name>`,
`from backend.api import <name>`, `dir()` and the qualified
aliases (`security_create_run`, `data_analysis_create_run`, …)
behave exactly as before; unknown attributes still raise
`AttributeError`. In eager mode (`SANGAM_LAZY_ROUTES=0`) the
conditional imports bind every name at startup in the original
order and `__getattr__` is never consulted.

**19 more modules (205 routes)** on the same mechanism —
first-request load under the innermost middleware, background
preload in the lifespan warm thread, kill switch unchanged:
analytics, automations, connectors, crew, data-analysis,
document-capability, extensions, learn, quality, routing, spec,
teams, voice, image-overlays, memory-v2, security, code-agent,
ops, chat-depth. Totals: **72 modules / 789 routes lazy, 469
eager routes at import** (was 674).

Selection rules otherwise unchanged: no public routes, no
top-level side effects beyond registration, nothing first paint
needs. Deliberately kept eager, with reasons recorded in
`lazy_routes.py`: public-route modules; first-paint/core-adjacent
(chat, chats, models, providers, projects, preferences,
settings, features, notifications/gotify bell); modules other
eager code imports helpers from at startup (agents via
agent_mcp, notebooks via chat_stream, media_jobs via
tools.builtin — making them lazy would not defer anything);
ordering-sensitive modules whose literal routes must beat an
eager parameterised route (fit before models, run_memory before
runs, chat_perfection before chats — late registration would
shadow them); compare (prompt_ide imports it, so registration
order would be dependency-driven); skills_v2 (registers on the
skills router, not the shared router).

- **Prefixes**: shared first segments use two-segment or
  wildcard prefixes (`agent/run|approve|plan`, `chats/*/tree|…`,
  `memory/*` for the parameterised `PUT /memory/{id}`,
  `notifications/channels`, `tools/search`). Core-traffic
  exclusion is pinned: `/chats`, `/chats/{id}`, `/projects`,
  `/skills`, `/artifacts`, `/knowledge/graph`, `/media`,
  `/approvals`, `/notebooks/{id}`, `/notifications`,
  `/user/settings`, `/models`, bare `/memory`, `/health`
  trigger no lazy load. A few prefixes deliberately also load a
  segment-sharer (`/teams/{id}/board` loads teams alongside
  team-mailbox; `/security/api-tokens` loads security alongside
  account-security; `/tools/search` loads tools alongside
  chat-depth) — harmless, and pinned as such.
- **Tables**: the new modules were the only startup importers
  of domain modules defining **10 tables** (backup_runs,
  crew_runs, diagram_brands, learner_progress,
  memory_transcripts, pbl_sessions, spec_chain_artifacts,
  pipeline_task_runs, pipeline_review_packages,
  pipeline_chain_reviews). `backend.api` eager-imports those
  domain modules (table registration is not route
  registration, P27 precedent), and `diagrams` / `spec_chain` /
  `learn.pbl` / `memory.transcripts` joined the
  `init_db`/`reset_db` registration lists (the others were
  already there). `Base.metadata` holds all **182 tables at
  import**, pinned.
- **Measured** (9 interleaved pairs, order alternated, import
  `backend.main` CPU, base worktree vs this branch): base
  4.454/4.364/4.240/4.480/4.400/4.301/4.041/3.946/4.196 s vs new
  3.590/3.728/3.851/3.699/3.826/3.640/3.460/3.387/3.460 s —
  **median 4.301 → 3.640 s (−0.661 s, −15%)**, new lower in
  every pair; peak RSS median 130.9 → 124.7 MB (−6.2 MB).
  Routes at import 469 vs 674; tables 182 both ways. The saving
  is startup-to-ready; total registration CPU moves to the
  background preload thread and is not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key) JSON is
  **byte-identical to base** (2,330 paths, 2,296,791 bytes,
  sha256
  `19413550545a6403dc20e460971f0dce62182bd5d973df642bd9e2c1b44712bc`
  both ways). Route set identical (1,258 on the shared router;
  eager kill switch verified 1,258 routes / 182 tables / names
  bound at import, in a fresh subprocess). First-match
  simulation over every route's concrete path+method proves no
  shadowing in list order **and reversed lazy order**.
  First-hit 401-not-404 pinned on both mounts for 22 new-area
  paths. Fresh-subprocess pin: importing `backend.api` loads
  none of the new modules; touching a re-export loads exactly
  its owner and returns the identical handler object.

## 2. Artifact version diff still quadratic at its cap

P28 bounded the remaining uncapped `difflib.unified_diff`
sites. The artifact version diff was capped (128k chars /
1,500 lines) and left alone — but at the cap an alternating-edit
diff still measured **0.22 s CPU** (500/1,000/1,500 lines:
0.024/0.096/0.22 s, ~4x per doubling), against **0.015 s** for
`backend.line_diff.unified_diff`. It now uses line_diff, whose
small inputs delegate to difflib exactly (byte-identical
ordinary version diffs, pinned) and whose large inputs are
patience-bounded. The caps and the 64k output limit are
unchanged.

Checked and already covered (not repeated): automation excerpt
diff (500-char excerpts), document compare similarity
(P18 shingle bound), dictionary suggestions (wordlist-bounded),
user-regex bounds, zip expansion, image pixel caps, sheet-rule
quadratics, atomic writes, grouping index, P27/P28 diff sites.

## 3. Corrupt PAT scopes blob: RecursionError sweep

P28 swept settings-blob readers. The same trap remained on
`scopes_json`: PAT auth (`backend/auth.py`) and the embed PAT
check caught only `ValueError`/`TypeError`, and the token list
(`_token_out`) had no guard at all, so a deeply nested stored
blob (`[[[…]]]` — damaged/imported/legacy data) raised an
uncaught `RecursionError` and 500'd every PAT-authenticated
request and the token list. All three readers now degrade
exactly as they already did for unparseable blobs (auth →
read-only default, embed → no scopes, token list → read-only
default; a non-list blob also degrades in the token list,
matching auth). An AST pin asserts every `scopes_json` load in
the backend is guarded (`RecursionError` or broad
`Exception`), so the trap cannot quietly return. The wider
`*_json` column family (~100 readers) was surveyed and left
for a future batch — see leftovers.

## Evidence

- New `tests/test_p29_perf_stress.py` 10 tests: lazy set 72 +
  prefix coverage for all 19 new modules on both mounts + no
  public routes, core-traffic exclusion + owner pins, no-shadow
  first-match in list and reversed lazy order (789 lazy / 468
  eager-with-methods), OpenAPI 2,330 paths + 182 tables +
  database registration lists, first-hit 401 on both mounts,
  fresh-subprocess lazy re-export identity, eager kill switch,
  artifact diff exact-small + bounded-at-cap + source pin, AST
  RecursionError guard pin, deep-blob degradation.
- P27/P28 pins updated with reasons: `/api/memory/entities`
  and `/api/agent/run` now load only their own lazy module;
  teams/memory/security/voice/crew/agent-run left the P28
  core-traffic list; lazy totals 53 → 72 modules, 584 → 789
  routes; `/api/teams/{id}/board` also loads teams_routes.
- Neighbours isolated (`--scratch-dir /dev/shm/s29perf`): new
  + P27/P28 perf + facade quality + docs-routes-drift + route
  hints **39 passed**; account-security/distribution/artifacts/
  automations/chat-depth/ops **75 passed**; learn/teams/voice/
  analytics/extensions/data-analysis/document-capability
  **101 passed**; crew/image-overlays/security-scan/voice-engine/
  memory/quality/routing **130 passed**; re-run after ruff
  fixes (new + facade) **16 passed**.
- Ruff: touched files at/below base count (174 vs 178 for the
  same set plus the new test; registration-order `I001` and
  lazy-import `PLC0415` findings carry explicit noqa reasons).
  Arch gate `count_docs_numbers.py --check-arch` exit 0 (111
  route modules, 182 tables, 1,327 endpoint rows).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by TestClient (401-not-404, both mounts) and the
  no-shadow proof; real-browser tab clicks into the new lazy
  areas are for the milestone tabs/smoke run. Background
  preload should make them indistinguishable from eager.
- Cold start is still breadth-bound on the remaining 469 eager
  routes. The recorded blockers for the rest are real:
  public-router modules need a public-router lazy design;
  agents/notebooks/media_jobs need their eager helper importers
  moved; fit/run_memory/chat_perfection need an ordering
  guarantee stronger than append-late; skills_v2 needs the
  skills-router mount handled. Total registration CPU is
  deferred to the background thread, not eliminated.
- `patch("backend.api.<lazy-handler>")` now triggers the
  owning module's load when mock reads the original — correct,
  but a test that patches without expecting registration would
  pay it once. No such patch exists in the suite today.
- The wider `*_json` stored-blob family (~100 readers, many
  catching only `ValueError`/`TypeError`, some unguarded)
  still 500s on a deeply nested blob; settings (P28) and
  scopes (this batch) are swept and AST-pinned, the rest is a
  future measured sweep, ideally behind one shared helper.
- Patience-diff granularity coarsens on huge no-anchor
  segments (P27 leftover, now also true of the artifact diff
  at its cap); counts there are truthful for the shown diff.
