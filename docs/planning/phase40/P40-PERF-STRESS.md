# P40-PERF-STRESS — remaining table splits, first-load headroom, conditional polls, races (Phase 40)

Branch `p40-perf`, base `a3f86896` (Phase 39 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held (i18n catalogue untouched),
flagged decisions untouched, no push/packaging/merge. No route,
tool, table or Alembic change; OpenAPI byte-identical to base
(2,334 paths, canonical sha256
`1cbf1c513f8574a5a2cb79deadc73b594d557d70408535837a91e2dd271a9bbe`).
Shared throttled VM; CPU figures are interleaved A/B medians, byte
and count figures exact.

## 1. Cold start: the remaining registration-only set splits

The eager route set stays at its first-paint floor (37 shared /
0 public). This batch split the remaining registration-only domain
modules — the P39-named leftovers plus their same-shape siblings —
into light `*_models` table modules (definitions unchanged, heavy
modules re-export the identical classes/constants, both
registration lists `backend.api` and `database._register_models`
name the light modules):

- `research/deep_research` (83 KB, 2 tables) →
  `research/deep_research_models`; `notify_channels` (26 KB, 2) →
  `notify_models`; `gotify` (24 KB, 2 + event/priority constants)
  → `gotify_models`; `note_graph` (23 KB, 1) →
  `note_graph_models`; `automation_integrations` (19 KB, 2) →
  `automation_integration_models`; `caldav_sync` (19 KB, 2) →
  `caldav_models`; `backup_jobs` (17 KB, 1) → `backup_models`;
  `account_security` (16 KB, 3) → `account_security_models`;
  `hook_monitor` (17 KB, 1) → `hook_models`; `phone_approval`
  (13 KB, 1) → `phone_approval_models`; `diagrams` (18 KB, 1 +
  brand defaults) → `diagram_models`; `engineering_pipeline`
  (10 KB, 2) → `engineering_models`; `embedding_guard` (8 KB, 1)
  → `embedding_guard_models`; `quick_notes` (6 KB, 1) →
  `quick_note_models`; `telemetry_export` (8 KB, 1) →
  `telemetry_models`; `durable_conversations` (8 KB, 1) →
  `durable_conversation_models`; `run_file_snapshots` (20 KB, 1)
  → `run_snapshot_models`; `learn/pbl` (15 KB, 1) →
  `learn/pbl_models`; `learn/progress` (4 KB, 1) →
  `learn/progress_models`; `memory/graph` (22 KB, 3) →
  `memory/graph_models`; `memory/log` (11 KB, 1) →
  `memory/log_models`; `memory/observations` (10 KB, 1) →
  `memory/observation_models`; `memory/standing` (10 KB, 1) →
  `memory/standing_models`; `memory/entities` (8 KB, 1) →
  `memory/entity_models`; `memory/transcripts` (2 KB, 1) →
  `memory/transcript_models`. 25 modules, 36 tables.
- `notifications.py` imported `dispatch_notification` at top
  level, pulling the whole channel stack (`notify_channels` +
  `gotify`, ~50 KB) into every startup via the eager
  notifications route; the import is call-time now (dispatch only
  runs when a notification is recorded with delivery on) and
  `notify_models` registers explicitly in `backend.api`.
- Lifespan-loaded modules honestly not split (compile would only
  move): `workflows` (266 KB), `kb_sync`, `crew`,
  `calendar_events`, `mcp_catalogue`, `durable_tasks`;
  `lan_pairing` is middleware; chat core
  (`chat_stream_routes`/`chats_routes`/`llm`/`rag`/`code_agent`/
  `feature_tools`) is first-paint.
- **Deferred at import** (pinned in a fresh subprocess; core
  traffic — settings/notifications/features/chats/projects —
  loads none of the 25): base heavy source **416,491 B**, light
  modules total **58,378 B**, net **358,113 B** of source no
  longer compiled at startup. 184 tables, eager 37/0, kill switch
  `SANGAM_LAZY_ROUTES=0` still registers 1,260 shared + 17 public
  / 184 tables.
- **Measured** (15 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the 25 heavy modules pre-imported
  before `backend.main` — the base registration cost — B =
  deferred; same tree both ways): A median **1.986 s** vs B
  median **1.907 s (−0.080 s, −4.0%)**, B lower in 9 of 15
  pairs; **peak RSS median 105.95 → 103.23 MB (−2.72 MB,
  −2.6%)**, B lower in 15 of 15. The deferred compile moves to
  first use / the background lazy-route preload and is not
  eliminated — startup-to-ready is what got lighter.

## 2. First load: chart renderer lazy-loads, headroom reclaimed

Base first-load was **453,796 B gz** (static-graph gzip-9 method,
45 graph modules) — 1,204 B under the 455,000 budget, and the
P26 pin (<452,000) had rotted. `data_chart.js` (3,112 B gz) now
lazy-loads from `message_view.js` on the first chart artifact
(react/figure precedent), with a stale-render guard so a cache
hit while the chunk is pending still wires actions once with the
real chart. The conditional-poll wiring (§3) adds back ~797 B gz.
**Net first-load 451,481 B gz** (44 graph modules), headroom
**3,519 B** under the unchanged 455,000 budget; the P26 pin
passes again. The i18n catalogue (34,032 B gz) is the next byte
win but stays held with the language gate.

## 3. Mobile latency: conditional polls + hidden-tab guards

Four polling endpoints now revalidate by strong ETag
(`backend/conditional_json.py`: quoted sha256 of canonical JSON;
honours `X-Sangam-If-None-Match` — `If-None-Match` is a forbidden
fetch header — then `If-None-Match`, comma lists, `W/` prefix,
`*`; 304 carries `ETag` + `Cache-Control: private, no-cache` and
no body; direct handler callers with `request=None` still get the
plain dict, so existing tests/callers are unchanged):

- `GET /user/settings` (30 s visible-only sync; full 169-key blob
  once saved) — unchanged answers are 304/0 B instead of the blob.
- `GET /approvals/strip` (15 s fallback poll) and
  `GET /plan-usage` (60 s) — same treatment.
- `GET /chats/{id}/background-turns` (3 s while a turn runs; the
  payload carries turn content + steer text, up to 50 turns) —
  unchanged polls are 304/0 B.
- CORS `expose_headers` gains `ETag` so the desktop origin
  (:5500 → :8001) can read it cross-origin.
- Frontend: `http.js` treats 304 as non-error; settings store,
  approval strip/plan pill and background-turn poll send
  `X-Sangam-If-None-Match`, keep state on 304, reset the ETag on
  account init / successful save / chat switch.
- Hidden-tab guards added where missing: background-turn
  interval (3 s), data-analysis run poll (1 s), motion tick
  (2 s), media job watch, studio pipeline watch, teams monitor
  (5 s). Approvals/plan/settings/runs already guarded.

## 4. Stress: exactly-once transitions + payload bounds

- **Hunt advance/pause** (`hunt_campaign_routes`): advance was
  read-check-write — two concurrent advances could both run the
  stage, and a pause could be clobbered. Now an in-process claim
  (409 if already advancing, covers pause too) plus a conditional
  DB claim on the exact `(status, current_stage, updated_at)`
  read; the loser gets 409, a refusal after the claim leaves the
  campaign retryable. `AdvanceIn.payload` (raw dict) is bounded:
  300,000 serialized chars (422), endpoints ≤200/advance, kind
  ≤64, identifier ≤500, detail ≤2,000, chain links a list of
  ≤20 — previously an endpoints list minted brain rows without
  limit.
- **Trained-model single-active** (`eval_depth_routes`): activate
  retired siblings, but PATCH `status=active` did not — two
  actives per name were reachable. PATCH now retires siblings in
  the same transaction; activate is two conditional UPDATEs
  (retire others, activate target) in one transaction. Exactly
  one active per name; last activation wins whole.
- **Podcast render** (`polish_routes`): two concurrent renders
  both synthesised, and an edit landing mid-render was then
  marked `rendered`. Now an in-process render claim (409 on the
  second) and a conditional settle on the exact
  `(script_json, speakers_json)` rendered — an edited script
  keeps its scripted status, the audio returned is still the
  render asked for.

## 5. Evidence

- New `tests/test_p40_perf_stress.py`: **10 passed** — fresh-
  subprocess deferral + core-traffic exclusion, split identity
  (heavy.X is light.X) + registration-list pins, OpenAPI
  byte-identical + 184 tables, kill switch, first-load budget +
  chart lazy, conditional-poll frontend wiring, conditional
  endpoints 200 → 304 → changed-200 (settings/strip/background
  turns, plain-dict direct call preserved), hunt concurrent
  advance exactly-once + bounds, trained-model single-active
  (activate/PATCH/concurrent), podcast double-render 409 +
  edit-mid-render settle.
- Neighbours: P26–P39 perf + P39 mobile + opt8 frontend perf +
  wb_startup: **193 passed, 3 failed** — all three were
  registration pins naming heavy modules (`automation_
  integrations`, `engineering_pipeline`, `diagrams`); rolled to
  the light names (P39 precedent), re-proven in the next run.
- Domain neighbours (P40 + P27/P28/P29 + deep research, gotify,
  hunt campaign, ambient, ops channels/backups, chat depth,
  polish cluster, account security, settings API, scheduled
  notifications, learn, memory, diagrams): **247 passed, 3
  failed** — the P27 pin needed the comment-tolerant form (fixed,
  re-proven standalone) and 2 `test_memory.py` failures
  (`store_memory` external-connections fixture) reproduce
  identically at base `a3f86896` in this environment — not this
  batch. No other failures.
- Ruff: new files clean; touched Python files 245 → 200 findings
  vs base (unused table imports removed after the splits).
  `node --check` clean on touched JS.
  `scripts/count_docs_numbers.py --check-arch` exit 0 (111 route
  modules, 184 tables, 611 test files).
- No browser probe in this batch (subagent has no live browser):
  chart lazy render, conditional polls and hidden guards are
  pinned statically/unit; real desktop/phone retest is the
  milestone's and Abhishek's. Mobile latency is not claimed
  perfect from these numbers.

## 6. Honest leftovers

- Deferred compile moves to first use / background preload, not
  eliminated. Remaining eager heavy: `workflows` 266 KB +
  lifespan set, `lan_pairing` middleware, chat core.
- Crew `save_workers` last-writer-wins still needs a merge-rule
  design (P38/P39 leftover, untouched).
- Media-job cancel-running flag window (cancel accepted after the
  executor's last check → succeeded) unchanged; terminal writes
  still unconditional.
- Hunt/podcast claims are in-process; a multi-process deployment
  could still interleave at stage-record level (the hunt DB claim
  covers the advance-vs-advance/pause read race).
- Request-count reduction via `max-age`/SWR still needs a
  coordinator decision (WB-STARTUP stale-module window); lazy
  i18n catalogue still held with the language gate.
- Plan-usage conditional path is wired identically to the strip
  but unit-pinned only via the shared helper + frontend pin; the
  endpoint-level 304 test covers settings/strip/background-turns.
