# P42-PERF-STRESS — bounded web search, cached OpenAPI, conditional polls (Phase 42)

Branch `p42-perf`, base `c7f72b8b` (Phase 41 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held (i18n catalogue untouched),
flagged decisions untouched, no push/packaging/merge. No route,
tool, table or Alembic change; OpenAPI schema byte-identical to
base (2,334 paths, canonical sha256
`3136c1d42a166b10787ceec53d927d5d68cf3171186af4042f0e47446ec8a843`,
the Phase 41 seam pin; served body 2,328,801 B, sha256
`0ec3f497dae66a112dc10f149513bfb9b4327b0a5364323c1a4dbaf60cb3ba5a`,
identical before/after). Shared throttled VM with the other
Phase 42 batches running: wall figures are ranges/medians as
labelled, byte/count figures exact. P41 work (registry fsync,
ETag polls, lifespan 0.395 s, lazy 102/1,281, 37 eager) not
repeated.

## 1. Web search no-provider slow fail: bounded plainly

Phase 40 leftover: offline/no-key search failed at p50 10.4 s to
a 502. The arithmetic was worse: DuckDuckGo Lite (8 s cap) then
HTML fallback (shared 15 s fetch timeout, connect 8 s)
sequentially = **23 s worst**, and every later search re-paid
the 15 s HTML cap (only Lite had a cooldown). Bot-check retries
added 1 s + 2 s sleeps per endpoint with no overall bound, and
httpx read timeouts are per-read, so a trickling body could
outlive its cap.

- **One 10 s deadline** for a whole DuckDuckGo search, both
  endpoints and bot-check retries included, enforced per attempt
  with `asyncio.wait_for` (trickle-proof); each attempt's httpx
  timeout shrinks to the remaining budget, and retry sleeps
  never carry the search past the deadline. Deadline expiry is
  named plainly in the failure ("no answer within 10 s").
- **Caps tightened:** Lite 8/5 → 6/4 s, HTML gets its own
  10/5 s cap instead of the shared 15/8, keyed providers
  (Tavily/Brave/Exa/Serper) and SearXNG 20/8 and 15 → 12/5 s.
  Working endpoints answer in <1–2 s; these only bound dead
  waits.
- **Slow-fail cooldown:** a diagnosable failure that burned
  ≥4 s arms a 60 s cooldown in which searches fail fast with a
  plain message (try again in about a minute, or add a provider
  key). A research job's ~8 searches pay the dead-wait once,
  not 8 times. Fast failures (instant DNS/HTTP status) never
  arm it, so a quick fix retries immediately; success clears it.
- **Singleflight:** concurrent identical searches (provider +
  query + count + category) share one upstream request —
  in-flight only, nothing cached after completion, waiters
  shielded from each other's cancellation, per-caller list
  copies. One bot-check exposure instead of N on a stampede.
- **Measured** (simulated hang, 10× scaled caps/deadline,
  interleaved A/B against a base copy, 2 pairs): base
  `[2.301, 1.502, 1.502]` s for three searches → new
  `[1.001, 0.000, 0.000]` s. At real scale: worst first fail
  23 s → 10 s, repeats 15 s → ~0 s for 60 s. Live-network
  timing is not claimed from the simulation; the bound is
  structural and pinned in tests at scaled deadlines.

## 2. `/openapi.json`: exactly-once generation, cached bytes

Phase 40 leftover: 12.9–16.3 s / 2.32 MB to generate. Measured
at base here: cold app first document ≈ lazy load 7.7 s wall +
generation 8.4 s wall (3.2 s CPU) over 2,334 paths; the schema
dict was then cached by FastAPI, but **every repeat
re-serialised the 2,328,801 B dict (34–63 ms) and re-gzipped
it (51 ms, 278,157 B)** — HTTP repeats 86–113 ms plain /
166–199 ms gzip via TestClient, no ETag. FastAPI's
check-then-set cache also let concurrent first hits each pay
full generation.

- Generation is now **exactly-once under concurrency** (one
  lock in `install_openapi_hook`; 8-thread race pinned, one
  `ensure_all` + generation, seven waiters share the spec).
- The document is cached as **bytes**: repeats serve the
  identical cached body or the pre-gzipped variant
  (278,157 B), strong ETag per representation
  (`"0ec3f497…"` / `"0ec3f497…-gz"`),
  `Cache-Control: private, no-cache`, matching
  `If-None-Match` → 304/0 B. Body byte-identical to
  Starlette's `JSONResponse(spec)` — pinned by equality, not
  by re-derivation. Route replaced in place (same index,
  still before the SPA fallback), plain `def` handler so
  generation CPU stays in the threadpool off the event loop,
  HEAD and `/docs` verified.
- **Measured after:** HTTP plain repeat 5.5–8.2 ms (was
  86–113 ms); interleaved A/B under load, old
  serialise+gzip median 292.6 ms vs new cached-gzip HTTP
  median 84.0 ms (TestClient decompresses 2.32 MB client-side;
  wire is 278,157 B) vs new 304 median 21.7 ms. VM load from
  parallel batches inflates all three; the eliminated work
  (serialise + gzip per hit) is exact.
- **Deliberately not pre-generated at startup:** that would
  burn ~3.2 s CPU on every launch for a dev surface most
  sessions never open, competing with first paint/chat on a
  weak laptop. First hit still pays generation honestly;
  the lifespan lazy preload already removes the import half
  in production order.

## 3. Mobile latency: two more conditional polls

- `GET /data-analysis/runs/{id}` (1 s workspace poll, payload
  carries steps + result/chart) now revalidates by ETag
  (P40 `conditional_json` pattern, plain dict for direct
  callers); frontend sends `X-Sangam-If-None-Match`, 304 keeps
  the rendered run, ETag resets per run.
- Motion render watcher (2 s) now sends the ETag the
  media-job endpoint already supported since P41 — studio
  parity; the server side needed no change.
- First load: poll wiring lives in lazy create files;
  `test_p12_perf` budget tests pass unchanged.

## 4. Startup/import: measured, no regression claimed

7 interleaved fresh-process pairs (order alternated,
`backend.main` import, TEST_MODE): CPU median base 1.951 s vs
new 2.040 s (ranges overlap fully, parallel-batch load),
modules at import 999 both, peak RSS ~101.5 MB both. No
saving claimed; the added imports are starlette request/
response types already loaded and dev-surface stdlib imports
deferred into the OpenAPI hook.

## 5. Evidence

- New `tests/test_p42_perf_stress.py`: **10 passed** — bounds
  pinned, deadline bounds a hang + cooldown fails fast
  plainly, fast failure never arms cooldown, anomaly retries
  respect the deadline, singleflight (5 callers/1 upstream,
  no post-completion caching, shared failure then clean
  retry), OpenAPI byte-identical + 184 tables, served
  cached bytes/ETag/gzip/304/HEAD/docs, exactly-once
  generation under an 8-thread race, conditional frontend
  wiring, data-analysis run poll 200 → 304 → changed-200
  (plain-dict direct call preserved).
- Neighbours: websearch + opt6 research + data-analysis
  **100 passed, 1 skipped**; P40 + P41 perf **23 passed**;
  motion explainer + P27 perf + P10 field cache + docs-routes
  drift **45 passed, 4 skipped**; P12 perf **5 passed**.
  All via `run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/s42perf` (two early attempts died on
  a full /dev/shm from parallel batches; rerun clean).
- Ruff: new test file, `websearch.py`, `lazy_routes.py`
  clean; `data_analysis_routes.py` 26 findings = base count
  (pre-existing TID252/TRY301/PLC0415; import sort fixed).
  `node --check` clean on touched JS.
- No browser probe in this batch (subagent has no live
  browser): polls and OpenAPI serving are pinned
  unit/HTTP-level; real desktop/phone retest is the
  milestone's and Abhishek's. Mobile latency is not claimed
  perfect from these numbers.

## 6. Honest leftovers

- First `/openapi.json` hit still pays generation (~3.2 s CPU
  here after preload; ~16 s wall from a fully cold app).
  Bounded to exactly once and cached thereafter; pre-warming
  was declined on weak-laptop CPU grounds above.
- The 60 s search cooldown can briefly refuse a search after
  the network recovers; the message says so plainly and a
  keyed provider bypasses DuckDuckGo entirely. Singleflight
  shares one caller's failure with concurrent identical
  callers (same query, same instant — retry is immediate
  after).
- Hunt/podcast in-process claims and crew rerun token
  read-modify-write (P40/P41 leftovers) unchanged.
- Request-count reduction via `max-age`/SWR still needs a
  coordinator decision (WB-STARTUP stale-module window);
  lazy i18n catalogue still held with the language gate.
