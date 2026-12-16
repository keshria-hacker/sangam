# P31-PERF-STRESS — lazy slice 7 (public-route modules), devices/voice bounds (Phase 31)

Branch `p31-perf`, base `eff22c31` (verification + Q1–Q3 refinement
complete). Counts unchanged: 729 / 4 / 0. Language held, flagged
decisions untouched, no push/packaging/merge. No route/tool/table/
Alembic/frontend change (first-load untouched). Shared throttled VM;
CPU figures are interleaved A/B medians, byte and count figures
exact.

## 1. Cold start: lazy registration extended to 84 modules

**5 more modules (121 routes: 111 shared + 10 public)** —
distribution (22+5), polish (20+2), deferred (16+1),
run-guardrails (15+1), workflows (38+1). Totals: **84 modules /
1,037 routes lazy (1,027 shared + 10 public), eager shared routes
at import 344 → 233, eager public routes 17 → 7.**

Their recorded eager reason was "public routes". That reason was
re-checked rather than assumed: Q3's agents slice proved the lazy
middleware loads the owning module before routing regardless of
auth, so a public route is served identically **when its path is
prefix-covered**. Every public path here is covered and pinned:
distribution `/public/page`, `/public/embed.js`,
`/public/embed/{id}/chat` (OPTIONS preflight included — the
middleware runs before routing for every method); polish
`/opensearch.xml`, `/opensearch-suggest`; deferred
`/notes/shared/{token}`; run-guardrails trigger webhook; workflows
webhook. First-hit is pinned with real public 200s (OpenSearch,
embed script, suggestions) plus 401-not-404 on the authenticated
areas, both mounts.

Kept eager, with reasons re-verified this batch:

- **chat_share**: its literal `GET /chats/shared` would be shadowed
  by eager `GET /chats/{chat_id}` if appended late (it registers
  before chats_routes today precisely so the literal wins).
- **devices**: pairing is the phone first-run journey, its tables
  live in the module, and it is a low-coverage area being hardened
  below instead.
- **artifacts**: eager helper importers in chats/projects.
- Plus the P30 first-paint/helper/ordering set (chat, chats,
  models, providers, projects, preferences, settings, features,
  notifications/gotify, files, knowledge, media, media_jobs, fit,
  run_memory, skills_v2, gateway_v1, agent_mcp, doctor).

Details:

- **Prefixes stay specific on shared segments**: deferred owns
  `telemetry/config|export` only (`telemetry/contract` stays
  analytics), run-guardrails owns `approvals/pending` +
  `approvals/*/decide` only (`approvals/strip` etc. stay ambient),
  polish owns the whole `search` segment (no other module serves
  `/search*`), bare `/notes` stays notebooks' while
  `/notes/shared/*` also loads deferred. Core-traffic exclusion is
  pinned including `/api/chats/shared`, `/api/devices`,
  `/api/approvals`.
- **Tables**: the five modules were transitively registering 19
  tables (distribution pages/embeds/annotation-eval, polish
  group-chat/podcast, deferred quick-notes/CalDAV/telemetry,
  workflow versions — plus calendar and account-security tables
  only these eager modules pulled in). Their eight domain modules
  (`distribution`, `polish_cluster`, `quick_notes`, `caldav_sync`,
  `telemetry_export`, `workflows`, `calendar_events`,
  `account_security`) join the eager domain imports in
  `backend/api.py`; metadata holds **183 tables at import**, pinned
  in a fresh subprocess.
- **Re-exports**: workflows' 17 handler names resolve through
  `backend.api.__getattr__` like the P29–P30 set; identity pinned.
- **Spurious-load fix found by the neighbour suite**:
  `_candidate_tails` stripped *any* second path segment as if it
  were a version, so `/api/tools/search` matched polish's `search`
  prefix (and `/api/<anything>/workflows` would load workflows).
  The version segment is now stripped only when it looks like one
  (`v\d+`); pinned. Harmless to routing before, wasteful and
  confusing; now exact.
- **Measured** (7 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the five modules pre-imported before
  `backend.main`, i.e. base-equivalent registration at startup,
  B = lazy; same tree both ways so the only difference is when
  registration happens): A 2.668/2.496/2.436/2.517/2.507/2.646/
  2.649 s vs B 2.588/2.405/2.450/2.432/2.410/2.668/2.528 s —
  **median 2.517 → 2.450 s (−0.067 s, −2.7%)**, B lower in 5 of 7
  pairs; **peak RSS median 120.7 → 116.8 MB (−3.9 MB)**. Wall time
  on this contended VM is too noisy to claim. The saving is
  startup-to-ready; total registration CPU moves to the background
  preload thread and is not claimed saved. (True-base import before
  the slice measured median ≈2.35 s CPU in a separate, quieter
  window — machine drift is exactly why the interleaved pair is
  the evidence.)
- **Identity**: after the lazy slice alone, OpenAPI canonical
  (sorted-key) JSON was **byte-identical to base** (2,334 paths,
  2,457,915 bytes, sha256
  `b319578c691a97b32d5a837ba360f848db5448d938ec6fdbeadc9b85457103bd`
  both ways). The devices input bounds in §2 then deliberately
  changed the pairing input schemas (+151 bytes: `maxLength` +
  `additionalProperties: false` on `PairingStartIn`/
  `PairingPresentIn` only; paths unchanged at 2,334, final sha256
  `4f660102e2d88ac97d63356dece6ba7d0e8b04da1713a282a88c8bdd2a890032`).
  Route set identical (1,260 shared + 17 public; eager kill switch
  verified in a fresh subprocess). First-match simulation over
  every route's concrete path+method proves no shadowing on
  **both routers** in list order **and reversed lazy order** — the
  public-router proof is new this batch, since public routes are
  now lazy.

## 2. Devices (47.2% coverage area): bounded inputs, bounded cache

- **Pairing inputs bounded + strict**: `PairingStartIn`/
  `PairingPresentIn` were unbounded and dropped unknown fields —
  on the public phone front door, a megabyte `secret`/`code` was
  hashed and queried whole and a megabyte `device_name` persisted
  whole (column is `String(200)`). Now `extra="forbid"` with
  `pairing_id` ≤128, `secret` ≤256, `code` ≤32, `device_name`
  ≤200: plain 422 before any DB work. Frontend payloads unchanged.
- **PAIRINGS cache pruned**: it only ever grew, and every code/
  secret presentation linearly scanned + swept every pairing ever
  made. `prune_pairings()` drops terminal-and-expired entries
  (the DB row hydrates the same claimed/denied/expired status on
  demand, so exactly-once claim and the denied distinction
  survive); live and terminal-but-unexpired entries are kept.
  Called from create/find.
- **Cache races closed**: create's live-code uniqueness
  check-then-add and prune's delete-while-find-iterates were racy
  under concurrent host/phone requests; an `RLock` serialises
  create/find/prune/expire-all. Pinned with 40 concurrent creates
  (unique ids + codes) and concurrent present+prune.
- **Bounded lists**: pairing hydration loads the newest 100 rows
  (was every row ever, on every list); device list capped at 500.
  Older pairing rows still hydrate individually by id/secret/code.

## 3. Voice engines (52.4% coverage area): load once, bound everything

- **Local models loaded once, not per probe**:
  `describe_engines()`/`resolve_*` build a fresh engine object per
  call, and the pipeline/model cache was an *instance* attribute —
  every voice-status probe re-initialised Kokoro/faster-whisper,
  and every load failure was retried unthrottled. The cache is now
  class-level under a lock (concurrent first loads init exactly
  once, pinned with 8 threads), and failures retry at most every
  30 s (installing the package mid-run still recovers without a
  restart).
- **Kokoro synthesis**: samples are clipped to [-1, 1] before
  int16 conversion (out-of-range used to wrap to the opposite
  sign), speed is clamped finite 0.25–4.0 for direct callers
  (NaN never reaches the pipeline), and total PCM is capped at
  64 MiB with a plain error.
- **Engine-server responses streamed + capped**: OpenAI-compatible
  speech was `resp.content` whole; now streamed with the same
  64 MiB cap (voices 4 MiB, transcription 16 MiB). Wrong-shape JSON
  (list instead of object, non-list voices) degrades plainly
  instead of crashing on `.get()`. The voices cache returns a copy
  so caller mutation cannot poison it.
- **Windows-safe filenames**: the faster-whisper temp-file suffix
  was everything after the last dot (`x.webm/../../evil`, 500-char
  extensions reached `NamedTemporaryFile` verbatim); only a short
  alphanumeric extension survives now. Multipart upload names are
  sanitised of separators/quotes and length-capped.

## Evidence

- New `tests/test_p31_perf_stress.py` 18 tests: lazy set 84 +
  prefix coverage incl. every public path on both mounts,
  core-traffic exclusion + owner/sharer pins, spurious-tail pin,
  no-shadow first-match on both routers in list and reversed lazy
  order (1,027+10 lazy / 232+6 eager-with-methods, per-module
  counts), OpenAPI 2,334 paths + 183 tables, first-hit 401s +
  public 200s, fresh-subprocess lazy re-export identity, eager
  kill switch, pairing input bounds/strictness, cache prune
  semantics, concurrent pairing creation/presentation, kokoro/
  whisper load-once + failure throttle, clip/speed-clamp/bounded
  synthesis, suffix/upload-name sanitising, capped speech
  response, wrong-shape JSON, voices-cache copy.
- P27–P30/Q3 pins updated with reasons: lazy totals 79 → 84
  modules, 916 → 1,027 shared lazy routes (1,037 with public),
  eager 343 → 232 with methods (233 routes), P27's
  no-public-routes guard gains the five named P31 exceptions
  (their public-path coverage is pinned in the P31 file).
- Neighbours isolated (`--scratch-dir /dev/shm/p31perf`): new +
  P27/P28/P29/P30 perf + Q3 **71 passed**; voice/voice2/P3-9 +
  P23/P29 link-device **75 passed, 2 failed** — the 2 are the
  known virtual-adapter environment failures Q3 classified
  (this VM has no real LAN adapter; `_lan_problem` untouched by
  this batch); distribution/polish/deferred/guardrails/workflows
  suites **127 passed**; batch6_lan + p7_2b **9 passed, 23
  failed** — exactly the 17+6 environment failures Q3 classified,
  same set, pairing not claimed working.
- Ruff: touched test files clean; backend touched set
  lazy_routes 0→0, lan_pairing 16→16, devices_routes 42→42,
  api.py 20→17, voice/engines 25→26 (one extra return-count
  finding in `list_voices`, partly offset by removed try/else).
- Arch gate `count_docs_numbers.py --check-arch` exit 0
  (111 route modules, 183 tables, 1,329 endpoint rows).
- Coverage was not re-measured this batch; the devices/voice
  tests are behavioural (bounds, races, load-once, corrupt
  shapes), not coverage gaming, and no new percentage is claimed.

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by TestClient (401s + public 200s, both mounts) and the
  both-routers no-shadow proof; real-browser tab clicks into
  workflows/distribution/etc. are for the milestone tabs/smoke
  run. Background preload should make them indistinguishable
  from eager.
- Cold start is still breadth-bound on the remaining 233 eager
  shared routes. Recorded blockers stand: chat_share (literal
  shadow), devices (first-run journey + in-module tables),
  artifacts/media/media_jobs/knowledge (eager helper importers),
  fit/run_memory (ordering), skills_v2/gateway_v1/agent_mcp/doctor
  (own routers), first-paint core. Total registration CPU is
  deferred to the background thread, not eliminated.
- The pairing cache prune relies on the DB row as fallback;
  a pairing created in a process that dies before `_persist_pairing`
  commits was already unrecoverable before this batch and remains
  so (start persists before returning the QR).
- Voice live legs remain unexercised (no kokoro/faster-whisper/
  engine server here); load-once is pinned with fakes, and the
  real model-load cost saving is the mechanism, not a measured
  number. SG-0676 stays Partial.
- LAN/pairing environment failures on this VM are unchanged;
  pairing is not claimed working until Abhishek retests on his
  real phone.
