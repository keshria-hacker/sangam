# P36-PERF-STRESS — lazy slice 12, media-job stress (Phase 36)

Branch `p36-perf`, base `684d0db5` (Phase 35 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched; cold-open quality preserved — the launcher
still waits patiently and opens the browser itself, calm banner
unchanged, and startup-to-ready is what got faster). Shared
throttled VM; CPU figures are interleaved A/B medians, byte and
count figures exact.

## 1. Cold start: lazy registration extended to 102 modules

**2 more modules (14 routes, all shared)** — media (6) +
media_jobs (8). Totals: **102 modules / 1,281 routes lazy, eager
shared routes at import 51 → 37, eager public 0 → 0.**

Their recorded eager reasons were re-checked rather than assumed:

- **media** stayed eager for the helper web eager
  chats/chat_stream/transcript/chat_media/motion_explainer import
  (save/load/resolve/content-parts/serve). The helpers now live in
  the light `backend.media_store` (Q3/P32/P33/P35 precedent:
  agent_access, artifact_staging, file_preview, project_access)
  and `media_routes` re-exports the identical objects, so call-time
  `from .media_routes import save_media_file` importers and their
  patch points in lazy/background callers are unchanged; the five
  eager importers (plus lazy image/image_overlays) use the light
  module. No startup caller fetches `/media/*`: upload is a
  composer action, `GET /media/{id}` fires when a chat with stored
  images opens, and the background preload covers both.
- **media_jobs** stayed eager for the single `_execute_media_job`
  import in eager `tools.builtin` (the motion tool). That is now a
  call-time import in the motion handler — first motion render
  pays it, and a patched executor is still picked up because the
  import resolves at call time. Its fetches are Create/media/
  studio tabs on demand; nothing polls `/media-jobs` at startup.
- Prefixes stay specific: media owns `media/upload$`,
  `media/import$`, the bare item `media/*$` (new wildcard-exact
  `*$` form in the matcher) and `media/*/claim|export` —
  `media/graph/*` and `media/*/rerun|vary` never load it; POST
  `media/overlay|storyboard` co-loads it via `media/*$` (recorded
  sharer, no method+shape clash: media has no POST `/media/{id}`).
- Tables: media/media_jobs tables live in `models` (already
  eager); metadata holds **184 tables at import**, pinned in a
  fresh subprocess, table set identical to base.

Kept eager, reasons re-verified: chats/chat-stream (first-paint
core — sidebar chat list and the first message), settings/
features/notifications (startup fetches / badge poll; the three
modules total 7 routes / ~280 lines, so lazying them would trade
first-paint data for a few ms — not taken).

- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the two modules pre-imported before
  `backend.main`, B = lazy; same tree both ways): A 2.317/2.191/
  2.226/2.259/2.249/2.367/2.156 s vs B 2.171/2.361/2.237/2.456/
  2.204/2.061/2.111 s — **median 2.249 → 2.204 s (−0.045 s,
  −2.0%)**, B lower in 4 of 7 pairs (noisy at this size, claimed
  as measured); **peak RSS median 109.4 → 108.8 MB (−0.6 MB)**,
  B lower in 7 of 7. The saving is startup-to-ready; total
  registration CPU moves to the background preload thread and is
  not claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,312,829 bytes,
  sha256 `f0532120de34dadc9cf5f7f60465f58eb4af6b26de042389e09c56af2b9f3452`
  both ways). Route set identical (1,260 shared + 17 public +
  45 skills + 7 gateway + 3 Ollama + 2 Gemini + 2 MCP; eager
  kill switch verified in a fresh subprocess). No shadowing on
  any router in mount order, either lazy order
  (dependency-respecting; 1,342 served routes). First-hit real
  requests in a fresh subprocess: core traffic
  (settings/notifications/features/chats/models/projects) loads
  neither module; first hits reach the real handlers (401s).

## 2. Stress: media-job cancel/claim races, corrupt state, bounds

- **Cancel vs approve race**: `POST /media-jobs/{id}/cancel` on a
  pending/awaiting job was check-then-write. A concurrent approve
  could win its conditional transition (running + executor
  queued) and then cancel's write clobbered the job to cancelled
  while the executor still ran and overwrote the terminal state —
  cancel silently lost, spend duplicated. Cancel is now a
  conditional update from the exact status read (the P35 approve
  sibling); a loser re-reads and answers for the state that won
  (running → cooperative flag, terminal → 409).
- **Executor claim race + corrupt pre-claim state**: the worker's
  refresh-then-write claim had the mirror window against cancel
  (cancel lands between refresh and commit, claim clobbers it
  back to running). The claim is now conditional on status in
  (pending, running) — cancelled/terminal/checkpoint-paused jobs
  are never claimed. Non-dict corrupt `input_json`/`result_json`/
  `pipeline_state` and a non-integer `next_stage` used to crash
  before the worker's try and strand the job; they degrade to {}
  / stage 0 and the job fails with a named error instead.
- **Bounded job inputs**: text/prompt/scene were schema-capped,
  but chapters/steps/pipeline/edit_options/scenes and the short
  string fields were not — an 8 MiB body could persist as
  `input_json` and audiobook chapters could fan out into ~10,000
  TTS spans, bypassing the 8,000-char text cap. Handler-level
  bounds (OpenAPI unchanged, named 422 up front): ≤200 chapters /
  ≤200,000 chapter-text chars with text/title shape checked,
  ≤200 steps, ≤200,000 serialized chars for pipeline/
  edit_options/scenes, string caps (kind 32 = the column, voice
  200, …), and `budget_cap_usd` finite and ≥ 0 (NaN passed the
  old pipeline check's `< 0` test shape).

## Evidence

- New `tests/test_p36_perf_stress.py` 11 tests: lazy set 102 +
  prefix coverage on both mounts, core-traffic exclusion +
  recorded sharer, cross-router no-shadow in mount order list +
  reversed (dependency-respecting, 1,342 served), OpenAPI 2,334
  paths + 184 tables, light-helper identity + importer pins,
  fresh-subprocess first-hit (37 eager shared, 0 public),
  eager kill switch, concurrent first-hit exactly-once,
  bounds accept/reject, cancel-loses-to-approve fake-DB race,
  conditional claim/cancel + corrupt-guard wiring pins.
- P28–P35/Q3 pins updated with reasons: lazy totals 100 → 102
  modules, shared lazy routes 1,209 → 1,223, eager shared
  51 → 37 (36 with methods), media/media-jobs left the
  core-traffic lists.
- Neighbours isolated (`--scratch-dir /dev/shm/p36perf`): new
  11 passed; P27–P35 perf + Q3 **121 passed** after pin updates
  (first run 7 failures, all this batch's own pin updates);
  media neighbours (foundation/phase4/batch11/p8/cancel-
  endpoints/stab6/p35-auto) **87 passed**. Arch gate
  `count_docs_numbers.py --check-arch` exit 0 (111 route
  modules, 184 tables, 1,329 endpoint rows).
- Ruff: new test file + `lazy_routes.py` clean; touched backend
  files no worse than base (media_routes/media_jobs/builtin
  improved or equal after import-sort/math/noqa fixes).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; real-browser
  media/Create clicks are for the milestone tabs/smoke run.
- The remaining 37 eager shared routes are first-paint core or
  startup-fetched as recorded (chats 26, chat-stream 3 incl. the
  WebSocket, notifications 3, settings 2, features 2, plus one
  endpoint-less route). Their combined registration is now the
  floor; further
  cold-start gains need a different lever than lazy slices.
  Total registration CPU is deferred to the background thread,
  not eliminated.
- Retry of a failed/cancelled job still creates one new job per
  call by design (sequential re-retries are legitimate); only
  approve/cancel/claim transitions are exactly-once.
- The conditional transitions are single-process/SQLite scope
  as elsewhere; a job already running still cancels
  cooperatively between units of work.
