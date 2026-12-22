# Q3-QUALITY — slow paths, SSRF pinning, cold start, coverage

Branch `q3-quality`, base `742763a9` (verification merge head).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Owner sequence: fix + refine quality,
access and usability before the next phase. Shared throttled VM;
timings are interleaved medians where stated, counts exact.

## 1. Slow paths (>15 s, wrong-typed fields ignored)

Probed before: `TourIn(max_stops="200", with_notes="yes", bogus=1)`
was accepted (coerced, unknown key dropped) and `max_stops=99999`
was silently clamped after the fact — a mistyped request ran the
full tour anyway. `/knowledge/reindex` ignored unknown query
parameters the same way, and its default batch embeds 200 files
sequentially with no per-request bound. Tour notes were up to 10
sequential model calls with no deadline, and `build_tour` ran on
the event loop.

Fixes:

- `TourIn` is `strict=True, extra="forbid"` with declared bounds
  (`max_stops` 1–500, `root` ≤500 chars, `model_id` ≤300): a
  wrong-typed or unknown field is a plain 422 before any graph
  work. The frontend sends `{save: true}` — unaffected.
- Tour notes are deadline-budgeted (45 s for the whole pass,
  per-batch `wait_for` on the remaining budget). Partial notes are
  kept and the shortfall is stated in `notes_unavailable_reason`;
  a model that never answers yields a structure-only tour with the
  reason, not an open request.
- `build_tour` runs in the threadpool (OPT-1 precedent).
- `/knowledge/reindex` rejects unknown query parameters with a
  plain 422 naming them, before any DB/embedding work.
- Each reindex request is time-budgeted (20 s): it stops between
  files, always processes at least one, and returns the resumable
  partial batch (`budget_exceeded`, `budget_seconds`,
  `next_after`, `remaining`, `done: false`). The frontend already
  loops on `next_after` with progress/stop, so its behaviour is
  unchanged except a single request can no longer run unbounded.
  One single huge file can still exceed the budget inside
  `index_document` (threadpool work cannot be safely interrupted);
  that is the honest bound.

## 2. SSRF TOCTOU residual (pixel-RAG render + yt-dlp fetch)

Before: both validated the URL, then handed the name to an external
program that re-resolved it and followed its own redirects — a
DNS-rebinding window, recorded as a residual.

Pixel-RAG browser render — now pinned:

- `render_page_tiles` resolves once via `ingest_url.resolve_url`
  and passes the validated address to the driver as `pinnedHosts`;
  Chromium launches with `--host-resolver-rules=MAP host ip`, so it
  never re-resolves the main host. `--no-proxy-server` is added for
  pinned/guarded runs (a proxy would re-resolve and defeat the pin;
  found by real-browser probe on this VM, whose env proxy silently
  bypassed the pin until the flag landed).
- `blockPrivateRequests` (pixel render only) intercepts every
  request in the driver: non-http(s)/ws schemes, localhost/.local/
  .internal names, literal non-public IPs, and names resolving to
  any non-public address are aborted at fetch time — redirects and
  subresources included; service workers are blocked so they
  cannot fetch outside interception. `isPublicIp` in the driver
  mirrors `ingest_url._is_public_ip` (CGNAT, documentation,
  benchmarking, ULA/link-local/multicast, v4-mapped).
- Residual, stated: for a non-pinned subresource host the driver's
  DNS check and Chromium's resolution are still two lookups — a
  narrow rebinding window remains there. The main host has none.
- Verified with a real Chromium run: `example.test` pinned to a
  local server rendered the page (Host header intact) while a
  metadata-IP subresource never reached the network.

yt-dlp media fetch — now pinned via a local validating proxy:

- `_PinnedProxy` binds 127.0.0.1 on an ephemeral port for the
  duration of the fetch; yt-dlp is pointed at it with `--proxy`
  and `--ignore-config` (a user config cannot override the proxy
  or inject flags). Every CONNECT (https) and absolute-form (http)
  target is resolved by the proxy, refused unless **every**
  resolved address is public, and connected to at the validated
  IP. Redirects re-enter the proxy and are revalidated the same
  way; the downloader never resolves a name itself.
- Residual, stated: a downloader path that ignores the proxy or
  speaks a non-HTTP protocol would bypass the pin. No external
  downloader is configured and config is ignored, which closes the
  known routes to that; extractor internals remain upstream's.
- yt-dlp is not installed on this VM, so the live download leg is
  unexercised here; the proxy itself is unit-tested (CONNECT
  tunnel, HTTP absolute-form, private/mixed-resolution refusal)
  and the command shape is pinned by test.

## 3. Cold start: lazy slice 6 (notebooks + agents)

Import profile at base (`-X importtime`, cumulative): backend.main
≈5.65 s cold on this VM; top eager route modules still registered
at startup included fit (122 ms), agents (90 ms), notebooks
(85 ms), artifacts (78 ms), workflows (73 ms) — each with a
recorded eager reason from P27–P30. Two reasons were single
helpers and are now removed honestly:

- notebooks was pinned by chat-stream importing
  `notebook_chat_file_filter` at top level → moved to light
  `backend/notebook_sources.py` (models only); notebooks_routes
  re-exports it and registers lazily (`notebooks`, `notes`).
  `note_graph` (note_link_index table, previously registered via
  notebooks_routes) joins the api.py domain table imports;
  metadata stays 183 tables at import.
- agents was pinned by agent-MCP routes importing `_get_owned` →
  moved to light `backend/agent_access.py`; agents_routes
  re-exports it and registers lazily (`agents`,
  `delegated-runs` — the latter caught by the new prefix-coverage
  test, a real miss). Agents owns one public route
  (`/agents/shared/{token}` link-shared card): the lazy middleware
  loads the module before routing regardless of auth, so it is
  served identically; pinned by test.

Totals: **79 lazy modules / 916 routes; eager routes at import
405 → 344.** OpenAPI canonical JSON byte-identical before/after
the slice (2,300,676 B, sha256 `1afc2d75…`, 2,334 paths).
Interleaved A/B import of `backend.main` (6 pairs, base worktree
vs q3): CPU median 2.50 s → 2.41 s, wall median ≈2.77 s → 2.47 s
on this throttled VM. Total registration CPU is unchanged (the
lifespan warm thread preloads lazy modules); the saving is
startup-to-ready, as with P27–P30.

Remaining eager modules keep their recorded reasons (public
routes: distribution/polish/deferred/chat-share/devices/
run-guardrails/artifacts/workflows; first-paint/core: chat,
chats, models, providers, projects, preferences, settings,
features, notifications, files, knowledge; helper importers:
media_jobs via tools.builtin, artifacts via chats/projects,
media via chat_stream/chats; ordering: fit, run_memory;
skills_v2/gateway_v1/agent_mcp own routers). Knowledge was
re-checked: lazifying it nets little because crawl_job + kb_sync
table registration would move into the eager domain imports.

Also fixed: rotted `database_source.count(...)` pins in the
P27/P28/P29 perf tests (WB-CODE unified the duplicated
init/reset registration lists into `_register_models`; the pins
failed on base) and the P28–P30 lazy-count pins (77/855/404 →
79/916/343).

## 4. Coverage

Full-suite coverage measured in 10 alphabetical sections
(540 test files, isolated runner, `--cov=backend`, sysmon core
on Python 3.12.3 / coverage 7.18 — enabled via a temporary local
config line for the measurement only and reverted before commit,
since `core = "sysmon"` would break Python 3.11, which
`requires-python` still allows). Sections ran up to 4-way
parallel on the throttled VM; two service restarts and two OOM
kills (section 01 under parallel load) forced relaunches —
completed sections were kept, killed ones rerun, so every section
below is a complete run. Per-section JSONs were unioned per file
(executed lines unioned; statements = executed ∪ missing):

**Union coverage: 86.39% — 100,319 / 116,118 statements,
537 backend files.**

Suite totals across the 10 sections: **7,617 passed, 39 failed,
7 errors, 112 skipped** (+71 subtests passed). No failure is
Q3-caused; classified:

- 25 LAN/pairing failures (batch6_lan 17, p7_2b_mobile_qr 6,
  p23_link_device 2): this VM has only virtual network adapters,
  so pairing correctly answers 409 where the tests expect a LAN
  address. Environment, not code; pairing is not claimed working.
- 8 frontend pin failures (design tokens / hardcoded hex / rgba
  waivers / design-slop / tab-strip): CSS changed by later BB
  batches after those pins were written; Q3 touched no frontend.
- 1 first-load headroom: 446,027 B gzip vs 446,000 B cap — the
  same frontend growth, 27 B over.
- 1 ruff tests-tree: unused `os` import in test_wb_startup.
- 1 loguru-sink white-box pin, 1 workflow pause/resume,
  1 auto-builder `workflows.async_client` attribute (absent on
  base too; order-dependent).
- 7 errors: Playwright Chromium launch closed under parallel
  load (ref4_controls).
- 1 Q3-caused, fixed: `read_text` without encoding in the new
  Q3 test file (p23_qa_windows pin caught it).

Lowest-covered large files (≥200 statements): devices_routes
47.2%, voice/engines 52.4%, connector_backends 60.9%, api.py
63.6%, code_agent_routes 66.0%, email_routes 67.9%. The stale
2026-10-07 baseline (66.27%, 950 tests, `fail_under = 66`) is
superseded by this measurement; the config value was not raised
in this batch — that is a deliberate follow-up decision, not a
silent change.

## Evidence

- New `tests/test_q3_quality.py`: 12 tests (strict tour input,
  notes deadline, route-level 422s, reindex budget resume, pixel
  pin payload + private rejection, driver isPublicIp under node,
  media proxy pin/refusal, fetch command shape, lazy prefixes).
- Affected suites re-run isolated: P27–P30 perf, P3-62 graph
  teaching, P22 RAG extract, P3-27 pixel RAG, P16-REF2, agents,
  P3-28 notebooks, P4-B1, P8-MEM1, SG-0652 browser scope.
  `/tmp` ENOSPC failures during two runs were concurrent-agent
  tmpfs fill, re-proven green on disk scratch.
