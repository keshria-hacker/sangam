# P30-PERF-STRESS — lazy slice 5, *_json sweep, bounded diffs (Phase 30)

Branch `p30-perf`, base `7ae922bd` (Phase 29 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic/
frontend change (first-load untouched at 444,790 B gz < 455,000).
Shared machine with other Phase 30 batches; CPU figures are
interleaved A/B medians, byte and count figures exact.

Note on the starting numbers: the task brief said 72 lazy modules /
789 routes / 469 eager. At base the eager count is 469, but the
lazy total is already **791** — the P29 late design-guide batch
(`dde049d1`, after the P29 perf record) added 2 lazy routes
(`/design-systems/import-markdown`, `/design-systems/{sid}/export`)
and 4 OpenAPI paths, taking the shared router to 1,260 routes /
2,334 paths. The P27–P29 perf pins still said 1,258 / 2,330; this
batch re-bases them with that reason recorded.

## 1. Cold start: lazy registration extended to 77 modules

**5 more modules (64 routes)** on the P27–P29 mechanism —
first-request load under the innermost middleware, background
preload in the lifespan warm thread, kill switch unchanged,
re-exported names through `backend.api.__getattr__` (19 more
names, 99 total): image (17), memory (18), gateway (3),
compare (7), chat-perfection (19). Totals: **77 modules /
855 routes lazy, 405 eager routes at import** (was 469).

Selection rules unchanged: no public routes, no top-level side
effects beyond registration, nothing first paint needs.
Deliberately kept eager, with reasons recorded in
`lazy_routes.py`: public-route modules (artifacts, workflows,
runs, distribution, polish, deferred, chat-share, devices,
run-guardrails, providers); first-paint/core (chat-stream,
chats, settings, features, models, providers, projects,
preferences, notifications, gotify, files); modules other
eager code imports helpers from at startup (agents via
agent_mcp + distribution, notebooks via chat_stream,
media_jobs via tools.builtin, artifacts via chats/projects,
knowledge via tools.feature_tools, media via chat_stream/
chats); ordering-sensitive literals (fit before models,
run_memory before runs); skills_v2 (skills router) and
gateway_v1/agent_mcp (own routers mounted by main).

Two recorded blockers were re-checked rather than assumed:

- chat_perfection was kept eager in P29 as ordering-sensitive
  before chats_routes. Path by path, its `/chats/{id}/...`
  sub-paths share no method+shape with an eager chats route
  (the old comment even named `/chats/export-folder`; the real
  route is `/chat/export-folder`). The no-shadow proof in both
  lazy orders pins it.
- compare is imported by the lazy prompt_ide module, so
  loading prompt-ide also registers compare (dependency-driven,
  harmless, pinned by prefix coverage); the reverse never
  happens. P29's "registration order would be dependency-driven"
  is true but, with the both-orders no-shadow proof, not a
  correctness problem.

- **Prefixes**: shared segments use specific prefixes — image
  owns `image` + `media/*/rerun|vary` only (bare `/media` and
  `/media/{id}` stay eager), gateway owns
  `gateway/status|config|sync` only (`/gateway/info|aliases`
  stay eager in gateway_v1), chat-perfection owns named
  `chats/*/` sub-paths + `chat/code-run|code-execution|
  export-folder` + `user/profile/avatar` (bare `/chats`,
  `/chats/{id}`, `/chat/temporary/stream` stay eager). Memory
  owns the whole `memory` segment: bare `/memory` is its own
  route, and memory_v2 paths (`/memory/entities`, …) load
  memory_routes alongside memory_v2 — a deliberate sharer,
  pinned. Core-traffic exclusion is pinned for `/chats`,
  `/chats/{id}`, `/projects`, `/skills`, `/artifacts`,
  `/knowledge/graph`, `/media`, `/media/{id}`, `/approvals`,
  `/notebooks/{id}`, `/notifications`, `/user/settings`,
  `/models`, `/gateway/info|aliases`, `/chat/temporary/stream`,
  `/health`.
- **Tables**: no new domain-table imports were needed — the
  five modules' tables (arena/blind-preference in
  `backend.models`, memory tables via the already-eager
  transcripts import, …) are registered at import; pinned at
  **182 tables** in a fresh subprocess.
- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU, base worktree vs this branch, contended
  machine): base 3.575/3.743/3.454/3.720/3.518/3.774/3.368 s
  vs new 3.596/3.686/3.433/3.289/3.370/3.380/3.363 s —
  **median 3.575 → 3.380 s (−0.195 s, −5.5%)**, new lower in
  6 of 7 pairs; peak RSS median 124.9 → 122.1 MB (−2.8 MB).
  Routes at import 405 vs 469; tables 182 both ways. The
  saving is startup-to-ready; total registration CPU moves to
  the background preload thread and is not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key) JSON is
  **byte-identical to base** (2,334 paths, 2,300,458 bytes,
  sha256
  `035f3bd79d3f1a193597e3231111a3a4d1e091222f61258ee824c573300a1f19`
  both ways). Route set identical (1,260 on the shared router;
  eager kill switch verified 1,260 routes / 182 tables / names
  bound at import, in a fresh subprocess). First-match
  simulation over every route's concrete path+method proves no
  shadowing in list order **and reversed lazy order**.
  First-hit 401-not-404 pinned on both mounts for the new
  areas. Fresh-subprocess pin: importing `backend.api` loads
  none of the five modules; touching a re-export loads exactly
  its owner and returns the identical handler object.

## 2. Corrupt stored `*_json` blobs: the P29 leftover sweep

P28 swept settings blobs, P29 swept PAT scopes, and recorded
the wider `*_json` family (~100 readers) as a future sweep.
This batch does it. An AST survey of the backend (migrations
excluded) found **98** `json.loads` readers of a `*_json`
stored column that a deeply nested blob (`[[[…]]]`, 20,000
deep in the tests) would crash with an uncaught
`RecursionError`: 73 caught only `ValueError`/`TypeError`,
25 caught nothing (quality-loop `_out` helpers, podcast
script/speakers, run steps, crawl resume state, tool-server
operations/last-test, …). One corrupt/hand-edited/legacy row
500'd every read of that surface.

- The 73 narrow guards gain `RecursionError` in the same
  handler, so a deep blob degrades exactly as an unparseable
  one already did (same default, same 422 where the handler
  converts — podcast patch).
- The 25 unguarded readers move to the existing shared helper
  `backend.jsonutil.loads_or` (already RecursionError-safe,
  P12), with the default the old `or "[]"`/`or "{}"` named.
  loads_or also degrades a wrong-shape blob (parses, but not
  the list/dict the column holds) to the default instead of
  crashing a later `.get()`/iteration — the corrupt-row rule
  the helper was built for. `last_test_json` degrades to
  `None`, matching its empty value.
- An AST pin asserts every `*_json` `json.loads` in the
  backend is guarded (`RecursionError`/`Exception`/bare), so
  the trap cannot quietly return; loads_or readers satisfy it
  by construction. Representative deep-blob degradation is
  pinned by direct calls (quality-loop outs, tool-server out,
  typed-decision record, sync_server_tools).

Checked and already covered (not repeated): settings blob
(P28), PAT scopes (P29), `json_store.read_json`,
`settings_blob.parse_settings_blob`, `loads_or` itself.

## 3. Bounded diffs: two quadratic sites, one whole-read site

- **Skill proposal** (`review_tools.skill_proposal`): diffed
  caller-supplied, uncapped `current`/`proposed` text with
  difflib. Alternating edits measured **0.113 / 0.377 /
  1.368 s CPU at 1,000 / 2,000 / 4,000 lines** (~4x per
  doubling) vs **0.088 / 0.018 / 0.028 s** for
  `backend.line_diff.unified_diff`, identical output. Now uses
  line_diff; small inputs delegate to difflib exactly
  (byte-identical ordinary diffs, pinned); the 8,000-char
  output cap is unchanged.
- **Automation excerpt diff** (`automations._diff_text`):
  excerpts are capped at 500 chars when written, but a
  legacy/hand-edited stored excerpt can be arbitrarily large
  and the diff was difflib. Same line_diff switch, same
  exact-small guarantee, output caps unchanged.
- **Run verification git diff**
  (`run_verification.reconstruct_diff_from_git`): `git diff`
  stdout and every untracked touched file were read whole and
  only then truncated to the 500,000-char cap, so a run that
  dumped a huge generated file was read into memory whole on
  every verification. Capture is now capped at the budget the
  record keeps (crew.worker_diff P28 precedent): streamed
  stdout read to cap+1 with the process stopped past it
  (stderr to a temp file, not a pipe, to avoid deadlock),
  untracked files read to the remaining budget. Output within
  the cap is byte-identical; past it, `truncated` says so
  honestly. Pinned with a real tmp git repo: small untracked
  file diff unchanged, ~1.4 MB untracked file returns
  truncated at ≤500,000 chars.

Remaining difflib sites checked: crew/run_verification
new-file diffs (`unified_diff([], lines)` — empty old side,
linear, and now budget-capped reads), document compare
similarity (P18 shingle bound), dictionary suggestions
(wordlist-bounded), reflection near-dup (matcher reuse
pinned earlier), local-language close matches
(wordlist-bounded).

## Evidence

- New `tests/test_p30_perf_stress.py` 12 tests: lazy set 77 +
  prefix coverage for all 5 new modules on both mounts + no
  public routes, core-traffic exclusion + owner/sharer pins,
  no-shadow first-match in list and reversed lazy order
  (855 lazy / 404 eager-with-methods, per-module counts),
  OpenAPI 2,334 paths + 182 tables, first-hit 401 on both
  mounts, fresh-subprocess lazy re-export identity, eager
  kill switch, AST `*_json` RecursionError guard pin,
  deep-blob degradation, skill-proposal + automation diff
  exact-small + bounded-at-4,000-lines + source pins,
  run-diff capped reads in a real git repo.
- P27/P28/P29 pins updated with reasons: lazy totals
  72 → 77 modules, 791 → 855 lazy routes (789 in the P29
  record + 2 design-guide routes), eager 469 → 405,
  router 1,258 → 1,260, OpenAPI 2,330 → 2,334 paths;
  `/api/memory` left the core-traffic list,
  `/api/memory/entities` now loads memory_v2 + memory.
- Neighbours isolated (`--scratch-dir /dev/shm/p30perf`):
  new + P27/P28/P29 perf **41 passed**; compare-arena /
  gateway-sync / run-verification / quality-loop /
  review-tools / openapi-tools / memory **92 passed** plus
  memory re-run **12 passed** (2 setup errors in the first
  run were `/dev/shm` full on the shared machine, not test
  failures — `database or disk is full`); polish-cluster /
  programmable-automations / image-gen / writing-polish
  **56 passed**.
- Ruff: `tests/` touched files clean. Backend touched set
  1,068 → 1,074 findings (base vs new, same file set plus the
  new test): the delta is relative-import (TID252) findings
  for the new `loads_or`/`line_diff` imports following each
  file's existing relative-import convention, plus the
  capped git read's branch/open-file findings, partly offset
  by removed difflib imports; import order (I001) was fixed
  where this batch introduced it.
- Arch gate `count_docs_numbers.py --check-arch` exit 0
  (111 route modules, 182 tables, 1,329 endpoint rows,
  535 test files).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit
  is pinned by TestClient (401-not-404, both mounts) and the
  no-shadow proof; real-browser tab clicks into the new lazy
  areas are for the milestone tabs/smoke run. Background
  preload should make them indistinguishable from eager.
- Cold start is still breadth-bound on the remaining 405
  eager routes. The recorded blockers for the rest are real:
  public-router modules need a public-router lazy design;
  agents/notebooks/media_jobs/artifacts/knowledge/media need
  their eager helper importers moved; fit/run_memory need an
  ordering guarantee stronger than append-late; skills_v2
  needs the skills-router mount handled; gateway_v1/agent_mcp
  need their main-mounted routers handled. Total registration
  CPU is deferred to the background thread, not eliminated.
- The `*_json` sweep covers readers whose argument names a
  `*_json` column. Stored-JSON readers that first copy the
  blob into a differently named variable, and non-`_json`
  stored text parsed as JSON, are not covered by the AST pin
  and were not swept.
- `git status --porcelain` in run verification is still
  captured whole (only the diff and untracked reads are
  capped); a repo with a huge untracked set pays that capture
  once per verification.
- Patience-diff granularity coarsens on huge no-anchor
  segments (P27 leftover, now also true of the skill-proposal
  and automation-excerpt diffs at large inputs); counts there
  are truthful for the shown diff.
