# P28-PERF-STRESS — lazy-route extension, bounded diffs, corrupt blob (Phase 28)

Branch `p28-perf`, base `0243ff00` (Phase 27 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic/
frontend change (first-load untouched). Shared machine with other
Phase 28 batches; CPU figures are interleaved A/B medians, byte
and count figures exact.

## 1. Cold start: lazy registration extended to 53 modules

P27 landed 30 lazy modules (271 routes; 987 eager, import CPU
median 3.88 → 3.29 s on that day's machine). This batch extends
the same mechanism — first-request load under the innermost
middleware, background preload in the lifespan warm thread,
`SANGAM_LAZY_ROUTES=0` eager kill switch — to **23 more modules
(313 routes)**: failure-modes, writing, account-security,
calendar, email, prompts, artifact-KV, conn2, tools, life,
everyday, prompt-IDE, project-plan, team-pipeline, team-mailbox,
agent-templates, spec-workflow, code-graph, deep
(council/debate/hive/hooks/worktrees/lessons/skills-creator/
personas), goals, memory-research, ambient, media-pipeline.
Totals: **53 modules / 584 routes lazy, 674 eager routes at
import** (was 987).

Selection rules unchanged from P27: no names re-exported through
`backend.api`, no public routes, no top-level side effects beyond
registration, nothing first paint needs. Deliberately kept eager:
public-route modules (distribution, polish, deferred, chat-share,
run-guardrails, devices), gateway_v1 (main imports its own
routers), notifications/gotify/ops (the bell polls at startup),
and core-adjacent chat/memory/models/projects/preferences.

- **Wildcard prefixes**: several new areas live under a
  parameterised parent (`/projects/{id}/specs|plan|grill|…`,
  `/teams/{id}/board|mailbox|monitor`, `/artifacts/{id}/kv|mcp`,
  `/prompts/{id}/versions`, `/notebooks/{id}/deep-research`).
  A literal prefix would either miss those routes or load the
  module on core traffic to the parent collection, so a prefix
  segment may be `*`, matching exactly one path segment.
  Core-traffic exclusion is pinned: `/projects`,
  `/projects/{id}`, `/teams`, `/skills`, `/artifacts/{id}`,
  `/approvals`, `/notifications`, … trigger no lazy load.
- **Tables**: the new modules were the only importers of nine
  domain modules defining **21 tables** (email ×4, engineering
  pipeline ×2, habits ×2, hook approvals, life entries, phone
  approval tokens, research ×2, team mailbox ×3, team pipeline
  ×5). `backend.api` eager-imports those nine domain modules
  (table registration is not route registration, P27 precedent),
  and `engineering_pipeline` / `team_mailbox` /
  `research.deep_research` joined the `init_db`/`reset_db`
  registration lists (the other six were already there).
  `Base.metadata` holds all **182 tables at import**, pinned.
- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU, base worktree vs this branch): base
  4.21/4.41/4.10/4.13/4.27/4.21/4.02 s vs new
  3.69/3.62/3.62/3.63/3.63/3.59/3.91 s — **median 4.21 → 3.63 s
  (−0.58 s, −14%)**, new lower in every pair; peak RSS median
  ~140.3 → ~130.8 MB (−9.5 MB). Routes at import 674 vs 987;
  tables 182 both ways. The saving is startup-to-ready; total
  registration CPU moves to the background preload thread and is
  not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key) JSON is
  **byte-identical to base** (2,330 paths, sha256
  `11373a0cdd1b5122aef70bef7a2d21a1415ab5270e80d2bd93bcbf543232a54c`
  both ways). Route set identical (1,258 on the shared router;
  eager kill switch verified 1,258 routes / 182 tables).
  First-match simulation over every route's concrete path+method
  proves no shadowing in list order **and reversed lazy order**
  (a first click can load modules in any order) — pinned in
  tests; shuffles were also clean in the design simulation.
  First-hit 401-not-404 pinned on both mounts for 14 new-area
  paths including wildcard-parent routes.

## 2. Remaining quadratic diffs

P27 bounded the autojunk=False sites. `difflib.unified_diff`
(default autojunk=True) is still quadratic when lines are unique:
**0.44 / 1.69 / 7.04 s CPU at 2k / 4k / 8k alternating lines**
(~4x per doubling). Three sites still used it on uncapped
content, computing the whole diff to show a slice:

- **Publish diff** (`distribution_routes.page_diff`): snapshot
  cap is 512 KiB (~25k short lines → ~70 s extrapolated), current
  artifact/note content uncapped, only 200 diff lines shown.
- **Pipeline snapshot diff** (`pipeline_agents`): workspace
  files read whole, diff returned whole.
- **Artifact-reproduce summary**: artifact content uncapped,
  40 lines / 8k chars shown.

All three now use `backend.line_diff.unified_diff`, whose small
inputs delegate to difflib exactly (byte-identical ordinary
diffs, pinned) and whose large inputs are patience-bounded
(20k alternating lines well under the 2 s test bound; counts
exact). Crew's untracked-file hunk rendering diffs against `[]`
(linear) and is untouched algorithmically.

## 3. Crew worker diff read whole files to keep 20k chars

`crew.worker_diff` captured full `git diff HEAD` stdout and read
every untracked file whole, then truncated the record to
20,000 chars — a worker dumping a huge generated file made every
diff view read it all into memory. Capture is now capped at the
kept budget (`_git_diff_capped` reads cap+1 chars and stops git;
untracked reads stop at the remaining budget). Output within
the cap is byte-identical; past it the kept prefix and the
honest `truncated` flag survive. Pinned with a real git repo:
small untracked hunk exact; 5 MB tracked + 5 MB untracked →
20,000 chars, `truncated=True`, fast.

## 4. Corrupt settings blob: RecursionError sweep

`parse_settings_blob` has guarded deep nesting since P12, but 17
direct `json.loads(...settings_json...)` readers caught only
`ValueError`/`TypeError`, so a deeply nested stored blob
(`[[[…]]]` — damaged/imported/legacy data) raised an uncaught
`RecursionError` and 500'd those surfaces, including
`GET /user/settings` itself. All 17 now catch `RecursionError`
and degrade exactly as they already did for unparseable blobs
(settings → `{}`, LAN → off, telemetry → opted out, …). An AST
pin asserts every settings-blob load in the backend is guarded
(`RecursionError` or broad `Exception`), so the trap cannot
quietly return.

Checked and already covered (not repeated): user-regex bounds,
zip expansion, image pixel caps, sheet-rule quadratics, atomic
writes, grouping index, patience diff sites from P27, artifact
version diff (1,500-line cap), automation excerpt diff (500-char
excerpts).

## Evidence

- New `tests/test_p28_perf_stress.py` 9 tests: lazy set 53 +
  prefix coverage for all 23 new modules on both mounts + no
  public routes, core-traffic exclusion + wildcard semantics,
  no-shadow first-match in list and reversed lazy order (584
  lazy routes), OpenAPI 2,330 paths + 182 tables + database
  registration lists, first-hit 401 on both mounts, pipeline/
  reproduce diff exact-small + bounded-large + publish-diff
  source pin, crew capped capture on a real git repo, AST
  RecursionError guard pin, deep-blob degradation.
- One P27 pin updated with reason: `/api/writing/rewrite` now
  loads `writing_routes` (only itself, never review/conn2).
- Neighbours isolated (`--scratch-dir /dev/shm/p28perf`): new +
  P27 perf + docs-routes-drift + distribution + crew +
  reproduce **72 passed**; email/calendar/account-security/
  artifact-KV/prompts/tools/ambient **50 passed**; team
  pipeline/mailbox, agent templates, failure modes, prompt IDE,
  writing studio **120 passed**; memory-research/deep-teams/
  codegraph/spec-workflow/everyday **95 passed, 1 failed** —
  `test_graph_check_route_reports_drift_without_rebuilding`
  fails identically on base `0243ff00` standalone and passes on
  this branch standalone (pre-existing flake, not this batch).
- Ruff: new test, lazy_routes, crew, artifact_reproduce clean;
  pipeline_agents at its base count (5 pre-existing). Arch gate
  `count_docs_numbers.py --check-arch` exit 0 (111 route
  modules, 182 tables, 1,327 endpoint rows).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by TestClient (401-not-404, both mounts) and the
  no-shadow proof; real-browser tab clicks into the new lazy
  areas are for the milestone tabs/smoke run. Background preload
  should make them indistinguishable from eager.
- Cold start is still breadth-bound on the remaining 674 eager
  routes (chat/memory/models/projects and other core-adjacent or
  public-route modules). Extending further needs first-paint
  traffic analysis or a public-router lazy design; not attempted.
  Total registration CPU is deferred to the background thread,
  not eliminated.
- Patience-diff granularity coarsens on huge no-anchor segments
  (P27 leftover, now also true of the three sites in §2); counts
  there are truthful for the shown diff.
- Crew diff past the cap shows a prefix cut at the budget, as
  before; the change is only that the rest is never read.
