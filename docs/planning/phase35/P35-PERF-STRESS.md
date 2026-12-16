# P35-PERF-STRESS — lazy slice 11, project/security stress siblings (Phase 35)

Branch `p35-perf`, base `9b7756df` (Phase 34 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched; cold-open quality preserved — the launcher
still waits patiently and opens the browser itself, calm banner
unchanged, and startup-to-ready is what got faster). Shared
throttled VM; CPU figures are interleaved A/B medians, byte and
count figures exact.

## 1. Cold start: lazy registration extended to 100 modules

**2 more modules (47 routes: 46 shared + 1 public)** — projects
(27) + providers (19 shared + 1 public health). Totals:
**100 modules / 1,267 routes lazy, eager shared routes at import
97 → 51, eager public 1 → 0.**

Their recorded eager reasons were re-checked rather than assumed:

- **projects** stayed eager for the helper web eager
  chats/chat_stream import (project context/excerpt/memory,
  owned/lock — P34 recorded the excerpt reader's web as "too deep
  to move safely this slice"). Re-checked: the web is three query
  builders plus `current_artifact_text`. The helpers now live in
  the light `backend.project_access` (Q3/P32/P33 precedent:
  agent_access, artifact_staging, file_preview) and
  `projects_routes` re-exports the identical objects; all five
  importers (chats, chat_stream, files, project_plan,
  spec_workflow) use the light module, so a files/plan/spec first
  hit no longer registers projects either. No startup caller
  fetches `/projects` — the sidebar fetches it only inside the
  history-filter dialog, hub/settings/engineering on demand.
- **providers** had no eager helper importer at all. Its public
  `/api/health` is not the launcher readiness probe — that is the
  app-level `/health` in `backend.main`, registered before the
  included routers so it answers while warm-up runs. Its other
  fetches (`/settings/providers` in settings/setup/chat key
  check, `/providers`, `/version`, `/about`) are on-demand and
  the background preload covers them; a first hit before preload
  finishes pays one import in the threadpool.
- Prefixes stay specific: `settings/providers` never loads on
  `/user/settings`; `models/inaccessible` co-loads the fit/models
  pair via their shared `models` prefix (recorded sharer).
- Tables: `goals`/`tasks` were registered only via projects
  (`goal_models`), so `backend.api` now eager-imports
  `goal_models`; metadata holds **184 tables at import**, pinned
  in a fresh subprocess, table set identical to base. Providers'
  tables live in `models`.

Kept eager, reasons re-verified: chats/chat-stream/media
(first-paint core or eager helper importers), settings/features/
notifications (startup fetches / badge poll), media_jobs (eager
helper importer `_execute_media_job` in `tools.builtin`).

- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the two modules pre-imported before
  `backend.main`, B = lazy; same tree both ways): A 2.456/2.328/
  2.331/2.370/2.350/2.343/2.356 s vs B 2.136/2.114/2.152/2.446/
  2.340/2.373/2.126 s — **median 2.350 → 2.152 s (−0.198 s,
  −8.4%)**, B lower in 5 of 7 pairs; **peak RSS median
  111.5 → 109.2 MB (−2.3 MB)**, B lower in 7 of 7. The saving
  is startup-to-ready; total registration CPU moves to the
  background preload thread and is not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,308,619 bytes,
  sha256 `2db099835014059e315e965e4a09e289f03164ab352b26c56c1042516a4f19b2`
  both ways). Route set identical (1,260 shared + 17 public +
  45 skills + 7 gateway + 3 Ollama + 2 Gemini + 2 MCP; eager
  kill switch verified in a fresh subprocess). No shadowing on
  any router in mount order, either lazy order
  (dependency-respecting; 1,342 served routes). First-hit real
  requests in a fresh subprocess: core traffic
  (settings/notifications/features/chats/models) loads neither
  module; first hits reach the real handlers (401s, public
  `/api/health` 200).

## 2. Stress: sliced-JSON call sites and project write races

- **Browser audit poc_reference, again**: P34 bounded the shared
  `audit_row` writer, but both browser call sites in
  `security_routes.py` still passed
  `json.dumps(result.results)[:2000]` — the writer received
  already-sliced invalid JSON, classified it as a non-JSON human
  reference, and stored the slice, so a long browser run's record
  still degraded on read-back. Call sites now pass
  `dumps_bounded_list(result.results, 2000)` (valid JSON, same
  cap); the httpx finding evidence sibling
  (`json.dumps(item)[:2000]`, display text) is bounded the same
  way.
- **Editor project update race**: `PUT /projects/{id}` owner path
  takes the project row lock and re-reads before the
  `expected_settings_revision` check; the editor-member path
  checked the revision and wrote with no lock, so a concurrent
  owner/editor pair could both pass and silently overwrite each
  other. Editors now take `lock_project_row` (same no-op UPDATE,
  no ownership check — role already proven) and re-read, exactly
  like the owner path.
- **Add-member duplicate race**: `POST /projects/{id}/members`
  did check-then-insert with no lock; two concurrent grants for
  the same account collided on the `(project_id, user_id)`
  primary key as a 500 instead of the documented duplicate 409.
  It now takes `lock_owned_project` before the check (the
  link-setter siblings already used `on_conflict_do_nothing`).

## Evidence

- New `tests/test_p35_perf_stress.py` 11 tests: lazy set 100 +
  prefix coverage on both mounts, core-traffic exclusion +
  recorded sharer, cross-router no-shadow in mount order list +
  reversed (dependency-respecting, 1,342 served), OpenAPI 2,334
  paths + 184 tables, light-helper identity + importer pins,
  fresh-subprocess first-hit (51 eager shared, 0 public),
  eager kill switch, concurrent first-hit exactly-once,
  poc_reference/evidence bounded-valid + text pins,
  `lock_project_row` lock/404, editor/member lock wiring pins.
- P28–P34/Q3 pins updated with reasons: lazy totals 98 → 100
  modules, shared lazy routes 1,163 → 1,209, eager shared
  97 → 51 (50 with methods), eager public 1 → 0.
- Neighbours isolated (`--scratch-dir /dev/shm/p35perf`): new
  11 passed; P27–P35 perf + Q3 **121 passed** (first run 7
  failures, all this batch's own pin updates — projects/health
  left the core-traffic lists, providers joined the public-route
  exception set, projects sharer on wildcard paths); providers/
  provider-keys/security/project-pack/docs-drift neighbours
  **138 passed** (50 subtests). Arch gate
  `count_docs_numbers.py --check-arch` exit 0 (111 route
  modules, 184 tables, 1,329 endpoint rows).
- Ruff: new test file + `project_access.py` clean; touched
  backend files no worse than base (api.py and projects_routes
  improved by the moved imports).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; real-browser
  projects/settings clicks are for the milestone tabs/smoke run.
- The remaining 51 eager shared routes are first-paint core,
  startup-fetched, or helper-bound as recorded (media_jobs via
  `tools.builtin` is the next helper candidate). Total
  registration CPU is deferred to the background thread, not
  eliminated.
- Existing audit rows already holding sliced invalid JSON stay
  as they are; readers degrade as before.
- The project row lock is the SQLite write lock (30 s busy
  timeout), single-process server scope as elsewhere.
