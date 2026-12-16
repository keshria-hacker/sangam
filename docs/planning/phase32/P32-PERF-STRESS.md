# P32-PERF-STRESS — lazy slice 8, settings-writer races (Phase 32)

Branch `p32-perf`, base `d7a7f4d4` (Phase 31 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic/frontend change
(first-load untouched). Shared throttled VM; CPU figures are
interleaved A/B medians, byte and count figures exact.

## 1. Cold start: lazy registration extended to 90 modules

**6 more modules (95 routes: 63 shared + 5 public + 27 skills-router)**
— chat_share (4+2), gotify (5), knowledge (23), devices (12+2),
artifacts (19+1), skills_v2 (27, on the skills router). Totals:
**90 modules / 1,132 routes lazy, eager shared routes at import
233 → 170, eager public 7 → 2, skills router at import 45 → 18.**

Their recorded eager reasons were re-checked rather than assumed:

- **chat_share** was kept eager because its literal
  `GET /chats/shared` "would be shadowed by eager
  `GET /chats/{chat_id}`". That is not so: the literal is on the
  **public** router, which `main` mounts **before** the shared
  router, so mount order — not registration order — decides, and
  late registration cannot shadow it. Pinned by a cross-router
  first-match proof (public, auth, shared, skills in mount order;
  1,328 served routes, list and reversed lazy order, 0 shadowed)
  plus a real first-hit: `GET /api/chats/shared` 200 and an invalid
  share token gets the handler's generic 404, not a 401 from
  `/chats/{chat_id}`.
- **artifacts**: eager chats/projects imported its staging helpers.
  Those helpers (`ArtifactIn`, `stage_artifact`, `locked_reply`,
  reply-family staging, …) moved verbatim to the light
  `backend/artifact_staging.py` (Q3 precedent); chats/projects/
  spec-workflow/data-analysis/review import from there, and
  `artifacts_routes` re-exports every name so existing importers
  keep identical objects (identity pinned).
- **devices**: pairing is the phone first-run journey, but the
  middleware loads the module before routing (public claim
  included) and the lifespan preload makes it a background cost;
  its tables live in `backend.lan_pairing`, now eager-imported by
  `backend.api`. Same for knowledge (`crawl_job` + `kb_sync`) and
  gotify (`gotify`): metadata holds **183 tables at import**,
  pinned in a fresh subprocess.
- **knowledge**: the recorded blocker was a helper import in
  `tools.feature_tools` — function-level, not startup. Prefixes
  stay specific (`knowledge/graph`, `…/search`, …) so the eager
  preferences retrieval-tuning routes never load it.
- **skills_v2** registers on the skills router, not the shared
  one; the same middleware + OpenAPI force-load cover it. Prefix
  `skills/*` so the bare `GET /api/skills` list (composer
  triggers) loads nothing, while `DELETE /skills/{name}` is
  covered.
- **gotify**: settings subpage only; the notifications bell
  (`notifications_routes`) stays eager and prefix-free.

Kept eager, reasons re-verified: fit + run_memory (literals that
eager `/models/{provider}` / `/runs/{run_id}` would shadow),
runs + media_jobs (live polling / eager helper importer in
`tools.builtin`), notifications (bell poll), preferences (profile
at startup), gateway_v1/agent_mcp (own routers in `main`), and the
first-paint core (chat stream, chats, models, providers, projects,
settings, features, files, media).

- **Re-exports**: artifacts' six and knowledge's two handler names
  resolve through `backend.api.__getattr__`; identity pinned.
- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the six modules pre-imported before
  `backend.main`, B = lazy; same tree both ways): A 2.665/2.337/
  2.272/2.643/2.348/2.522/2.536 s vs B 2.290/2.167/2.199/2.329/
  2.151/2.176/2.176 s — **median 2.522 → 2.176 s (−0.346 s,
  −13.7%)**, B lower in 7 of 7 pairs; **peak RSS median
  117.3 → 114.1 MB (−3.2 MB)**. The saving is startup-to-ready;
  total registration CPU moves to the background preload thread
  and is not claimed saved.
- **Identity**: after the lazy slice alone, OpenAPI canonical
  (sorted-key, compact) JSON was **byte-identical to base**
  (2,334 paths, 2,302,494 bytes, sha256
  `52b131885990590449cfefc970beea0a6f8596060e48acc6b6005fa611d3fbd6`
  both ways). The input bounds in §2 then deliberately changed
  four schemas (+63 bytes: `maxLength` on Gotify
  `server_url`/`token` and artifact `type`/`language`; paths
  unchanged at 2,334, final sha256
  `6b74720dd7d813acfed8bec613b33d21aa9314a4df12b4f0e5aa947c28f3469f`).
  Route set identical (1,260 shared + 17 public + 45 skills; eager
  kill switch verified in a fresh subprocess). No shadowing on
  any router in mount order, either lazy order (above).

## 2. Stress: settings writers, bounded inputs

- **GET /user/settings migration write took no lock.** The GET is
  a writer (one-time legacy migration persisted on read); a
  concurrent PUT landing between its read and commit was silently
  overwritten by the stale migrated blob. It now takes the same
  per-user `settings_write_lock` as PUT and every partial writer,
  re-reads and re-migrates inside it; the already-current common
  path stays lock-free. Pinned with concurrent GET+PUT on a legacy
  blob: the PUT value survives in either serialisation order.
- **Setup-preset merge took no lock and destroyed corrupt blobs.**
  `_write_settings` is a partial writer, but it merged into `{}`
  when the stored blob was corrupt and saved — wiping every other
  setting, exactly what the `settings_blob` fail-closed rule (P9)
  forbids for every other partial writer. It now serialises under
  `settings_write_lock` (read inside the lock) and raises the same
  honest 409, leaving the damaged blob untouched. Pinned:
  corrupt → 409 + blob byte-identical; concurrent merges keep
  both keys.
- **Bounded inputs**: Gotify `server_url` ≤2048 and `token` ≤512
  (were encrypted/persisted whole); artifact `type` ≤16 /
  `language` ≤32 (their column widths; SQLite ignores the width
  and persisted megabytes whole). Artifact content stays
  body-cap-bounded (deck/sheet JSON legitimately reaches the
  40 MiB large tier); frontend payloads unchanged.
- **Concurrent first hit**: 16 threads racing `ensure_module`
  register devices' 14 routes exactly once (pinned in a fresh
  subprocess).
- Checked and already sound, no change: corrupt settings blobs on
  read/PUT (guarded, 100 kB cap, migration shapes probed incl.
  bool/float/str/future versions), chat-share public body cap
  (97 bytes), knowledge query bounds, body-limit tiers (8/40 MiB),
  code-graph/memory-pool/gzip caches (all bounded LRU/byte caps).

## Evidence

- New `tests/test_p32_perf_stress.py` 11 tests: lazy set 90 +
  prefix coverage incl. every public path on both mounts,
  core-traffic exclusion + owner pins, cross-router no-shadow in
  mount order, list + reversed lazy order (1,328 served),
  OpenAPI 2,334 paths + 183 tables, first-hit 401s + public
  200/404s, fresh-subprocess lazy re-export + staging identity,
  eager kill switch, concurrent first-hit exactly-once, settings
  GET/PUT race, preset corrupt-blob 409 + concurrent merges,
  gotify/artifact input bounds.
- P27–P31/Q3 pins updated with reasons: lazy totals 84 → 90
  modules, 1,027 → 1,090 shared lazy routes (1,132 with public +
  skills), eager 232 → 169 with methods (170 routes), public
  lazy 10 → 15 / eager 6 → 1 with methods; artifacts/knowledge/
  devices/chat-share left the core-traffic lists.
- Neighbours isolated (`--scratch-dir /dev/shm/p32perf`): new +
  P27–P31 perf + Q3 **79 passed, 3 failed** — the 3 were this
  batch's own pin updates (P27 prefix/public guards needed the
  P32 exceptions) and a test-loop lock reuse, all fixed; then
  new + P27 + presets/gotify/settings/extensibility/artifacts/
  deep-knowledge/skills **212 passed, 2 failed + 8 errors**, every
  failure `ENOSPC` on the shared `/dev/shm` from parallel batches
  (not code); re-running the affected files plus P9 stress and
  P23/P29 link-device gave **74 passed, 2 failed** — the 2 are
  the known virtual-adapter LAN environment failures Q3
  classified (handler reached, honest 409; pairing not claimed).
- Ruff: new files clean; touched backend set lazy_routes 1→1,
  api.py 19→17, artifacts_routes 63→58, settings_routes 23→23,
  setup_presets 3→3, gotify 3→3, chats 86→86, projects 47→47,
  data_analysis 27→27, review 1→1, spec_workflow 1→1 (concise
  finding counts, base via stdin-filename).
- Arch gate `count_docs_numbers.py --check-arch` exit 0
  (111 route modules, 183 tables, 1,329 endpoint rows).

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by TestClient (401s + public 200/404s, both mounts) and
  the cross-router no-shadow proof; real-browser tab clicks into
  artifacts/knowledge/skills/settings and the real phone pairing
  journey are for the milestone tabs/smoke run and Abhishek's
  retest. Pairing is not claimed working.
- Cold start is still breadth-bound on the remaining 170 eager
  shared routes. Recorded blockers stand: fit/run_memory
  (literal shadowing), runs/media_jobs (polling/helper importer),
  notifications (bell), preferences (startup profile),
  gateway_v1/agent_mcp (own routers), first-paint core. Total
  registration CPU is deferred to the background thread, not
  eliminated.
- The settings GET migration still writes on read (by design,
  SG-0171); it is now serialised, not removed.
- LAN/pairing environment failures on this VM are unchanged.
