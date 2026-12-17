# P40 Night Testing — white box, black box, conditional, utilization, memory, performance, security, requirements

Abhishek's 2026-12-17 order: test Sangam A-to-Z, every test type, actual
numbers, fix defects found. Worker branch `p40-nighttest` from `ae10675a`
(Phase 40 batches merged, 729/4/0). Ran in parallel with the local-model
worker and the milestone suite on a contended machine (about 700 MB RAM
free at start, /dev/shm 800 MB shared with the milestone scratch) — probes
were sequential and frugal; timings below are therefore honest but not
quiet-machine numbers. Scratch `/dev/shm/s40night`, cleaned up after.
No push, no packaging, flagged items untouched, language held, text only
(screenshots internal only, not sent).

## Defects found and fixed (commit `fc8f34f3`)

Failing-first tests in `tests/test_p40_night_testing.py` (3 failed / 1
passed on the baseline, isolated runner), then fixed and retested:
new tests + `test_ratelimit_redis.py` + `test_p7_17_polish_cluster.py`
= **15 passed**.

1. **Rate limiter double-counted real-browser requests (conditional /
   utilization).** Cookie-authenticated requests carry no Authorization
   header, so the user-scope limit fell back to the same `ip:path` bucket
   as the IP limit and every request was recorded twice. Measured live:
   cookie-only `GET /api/user/settings` was cut off after **30** requests
   (configured ceiling 60/min/path); Bearer requests got the full 60.
   Any SPA polling a path faster than every 2 s would have hit 429 in
   normal use. Fix: skip the user-scope limit when no user identity is
   present (IP limit alone governs). Retest live: cookie-only now
   **60 ok, 61st 429**.
2. **Rate-limiter memory leak (utilization).** `MemoryStore` buckets were
   never pruned — every distinct `ip:path` key stayed in the dict for the
   life of the process (a 1,329-route sweep leaves ~1,329 keys). Fix:
   `_clean_old` drops empty buckets; `is_limited` no longer recreates
   them via the defaultdict.
3. **Unbounded search query (conditional).** `GET /api/search?q=` with a
   5,000-char query reached the provider and surfaced a **502**. Fix:
   plain **422** "Search query is too long. Keep it under 1000
   characters." (consistent with other query caps, e.g. chats `q`
   max 200).

## 1. White box

| Probe | Result |
| --- | --- |
| Route inventory | 1,161 `/api` paths / **1,329 operations** (OpenAPI); `/api/v1` aliases 1,326 ops; only 4 eager `/api` routes at create_app (lazy loading works) |
| Unauthenticated sweep, every op, dummy path params, `{}` bodies | **1,329 requests, 0 × 5xx**; 1,309 × 401, 7 × 200 (public: `/api/public/page`, `/api/public/embed.js`, `/api/opensearch.xml`, `/api/opensearch-suggest`, `/api/chats/shared`, `/api/health`, `/api/auth/status`), 6 × 404, 7 × 422; p50 7 ms, p95 146 ms, max 1,120 ms (first-touch lazy imports), 41.5 s total under contention |
| Authenticated GET sweep | **500 GET ops, 0 × 5xx**; 286 × 200, 180 × 404 (dummy ids), 31 × 422, 1 × 400, 1 × 403, 1 × 409 |
| Malformed/wrong-typed fuzz, 19 key mutation routes × 7 payloads (malformed JSON, wrong types, nulls, 300 k-char strings, deep nesting, array root, empty) with CSRF | **133 cases, 0 × 5xx**; 78 × 422, 49 × 404 (guessed route names that do not exist), 3 × 400, 1 × 201, 2 × 429; none slower than 3 s |
| Log-leak check | Sentinel password + sentinel provider key + bearer token **absent** from 4,150 captured log lines (sweep) and 581 lines (fuzz run); key also absent from set-key response and providers list |
| Coverage spot (cheap) | `backend.ratelimit` **92 %**, `backend.ratelimit_redis` 48 % (Redis paths unexercised — no Redis here) under the night + ratelimit tests; subset total 64 % vs the 66 % gate (expected for a 2-file subset) |

## 2. Black box (real server + Chromium, fresh DB then filled DB)

Cold start to `/api/auth/status` 200: **6.12 s** fresh DB, 7.62 s warm DB
(contended machine; in-process create_app 2.5–3.3 s quiet-ish, 16.6 s at
peak contention). Server RSS idle **128 MB**, 138 MB after journeys.

| Journey | Desktop 1400×900 | Mobile 390×844 |
| --- | --- | --- |
| First load (fresh DB, welcome → create account) | 2.07 s, 65 requests, 927 KB responses, 0 page errors (1 expected 401 console), overflowX 0 | 1.51 s, 64 requests, 725 KB, 0 page errors, overflowX 0 |
| Welcome → login/register → chat shell | Create-account overlay with plain words ("Your private AI workspace / Create your Sangam account"); after register, model picker shows Mock, composer primary + More | Same; centre tap reveals account form |
| Launcher destinations opened one by one | **15 opened** (New Chat tab, Documents, Automations, Email, Calendar, Image, Files, Overview, Work, Create, Knowledge, Library, Settings, Models, All features), each ~0.92 s incl. settle wait, **0 new page errors, overflowX 0 every time** | — |
| Design measurements | Tab strip **43 px**, background `rgba(0,0,0,0)` (transparent), lotus artwork visible across the whole surface (background everywhere), composer ~100 px incl. model row, overflowX 0 | overflowX 0 fresh and filled |
| Composer More | Opens plain panel (My sources only, Background, Temporary, Activity, "Sends to Mock ~0 tokens"), 0 errors | More button present |
| Model picker | Plain rows: Auto / Auto·Cheap / Fast / Coding / Thrifty with one-line explanations, Mock row "On this computer · test model", 0 errors | — |
| Settings | Opens from profile; plain sections (Provider API keys, Connection check, Models for this computer…), overflowX 0, 0 errors | — |
| UI chat (mock model) | Message sent from composer, reply rendered, UI shows **0.5 s**; chat appears in sidebar under TODAY | — |
| Filled DB load | — | 1.60 s, 64 requests; **warm reload 1.88 s, 64 requests, 61 × 304, 54 KB** transferred |
| Hidden-tab polling | 6 s visible: 0 requests; 6 s hidden (visibilitychange simulated): 1 request — no polling storm | — |

Artifacts panel was not opened as a distinct UI surface in this pass
(API routes covered in the authenticated GET sweep); recorded as a limit
below, not claimed.

## 3. Conditional / boundary

| Case | Result |
| --- | --- |
| Settings PUT wrong types + 200 k blob | 422 "settings too large" (plain); GET after still 200 |
| Settings PUT string instead of object | 422; GET after 200 |
| Corrupt settings blob written directly in DB (`{corrupt!!!`) | GET 200, `{"settings":{},"migrated":false}` — honest empty, no 500 |
| Wrong-typed blob in DB | GET 200, empty settings, no 500 |
| Chats pagination `limit=-1/0/100000/abc`, `offset=-5`, `page=999999` | All 200 (clamped/ignored), no 500 |
| Chat stream 0 messages / 201 messages | 422 / 422 (cap 200 enforced) |
| Chat Auto with no provider connected | 422 in 0.04 s, plain: "Auto found no connected model that can serve now. Connect a provider first." |
| Chat unknown model | 400 in 0.01 s, plain "Unknown model: …" |
| Web search offline/no key | 502 with provider detail; p50 **10.4 s** to fail in this sandbox (DuckDuckGo scrape unreachable/slow) — slow-fail recorded as a remaining item, not fixed tonight |
| Empty states | Fresh account: "No conversations yet." + suggested starts; empty search q → 422 plain |
| Registration after first account | 403 "An account already exists. Please sign in." (single-owner by design) |
| Rate-limit boundary | See defect 1: cookie 30 → fixed to 60/min/path |

## 4. Utilization / memory

| Measure | Number |
| --- | --- |
| RSS after create_app / lifespan | 105 MB / 126 MB |
| RSS after unauthenticated 1,329-route sweep (all lazy modules loaded) | 354 MB |
| RSS after authenticated GET sweep | 390 MB (peak observed in-process) |
| Leak loop 900 requests (chats/settings/status) | RSS **364 → 364 MB** (no growth) |
| Leak loop 400 requests | RSS **317 → 317 MB** |
| Automation load: create + 10 backup runs | 10 × 200 in 2.03 s; RSS 310 → 318 MB |
| Mock chat ×3 | RSS 218 MB after (TEST_MODE process) |
| DB size | Fresh DB 1.61 MB (189 tables); +40 chats → file 2.97 MB incl. WAL growth (WAL ~4.1 MB during writes — checkpoint behaviour, not row bloat) |
| CPU cold start | create_app 2.5–3.3 s typical here; full server to auth-status 6.1 s fresh under contention |

## 5. Performance

| Measure | Number |
| --- | --- |
| Cold-open banner (server → auth status) | 6.12 s fresh / 7.62 s warm (contended) |
| First chat (mock, API) | **1.67 s** first, 0.11 s / 0.16 s after |
| First chat (mock, UI) | 0.5 s shown in UI |
| Tab/destination open | ~0.92 s each incl. 0.9 s settle wait (i.e. render well under that), 15/15 clean |
| Chats list, 40 chats filled | p50 9.1 ms, p95 37.9 ms |
| Chat detail | p50 15.6 ms, p95 77.4 ms |
| Knowledge search (local) | p50 12.9–58.5 ms across runs |
| OpenSearch suggest | p50 9.5 ms |
| Settings GET / providers list / auth status | p50 10.2 / 7.9 / 4.2 ms |
| Mobile first load | 64 requests, 725 KB fresh; warm reload 61 × 304, 54 KB |
| Desktop first load | 65 requests, 927 KB |
| OpenAPI document | 2.32 MB, 12.9–16.3 s to generate (dev surface; recorded, not fixed) |
| Polling hidden tab | 1 request / 6 s hidden, 0 / 6 s visible idle |

## 6. Security boundaries (spot)

| Check | Result |
| --- | --- |
| Auth required | 1,309/1,329 ops 401 unauthenticated; only the 7 intended public GETs return 200 |
| CSRF | Mutations without `X-CSRF-Token` → 403 plain message (verified across fuzz targets before adding the header) |
| Owner scoping | Other-owner chat row inserted in DB: GET/PATCH/DELETE all **404**, absent from list, absent from OpenSearch suggest |
| SSRF pins (`/api/knowledge/ingest-url`, crawl) | 127.0.0.1, 169.254.169.254, 10.0.0.5, `[::1]`, decimal `2130706433`, hex `0x7f000001` all **422** "URLs pointing at private or local addresses cannot be ingested" in ≤0.04 s; `file://` 422 "Only http:// and https:// URLs can be ingested" |
| Secret scrubbing | Sentinel key/password/token absent from logs and API responses (above) |
| Login | Wrong password 401; lockout + endpoint rate limits present in code (5/min login) |

## 7. Requirements re-test sample

Random sample (seed 40) of **60 / 733** rows from
`FEATURE_TRACEABILITY.json`: all 60 Implemented, **0 FAIL** on the
evidence check — every sampled row has non-empty evidence and tests
entries; 31 distinct cited test files, all exist in the tree
(`contracts.py` = `backend/contracts.py`, `test_chat_manual.py` =
`tests/manual/`). Behavioural spot-run of cited files:
`test_extensibility_settings.py` + `test_provider_config_validation.py`
= **147 passed**. An earlier 3-file run showed 2 failed / 73 errors, all
`sqlite3.OperationalError: database or disk is full` from the shared
800 MB /dev/shm (milestone scratch held 546 MB) — environment, not
product; the same files pass standalone after scratch cleanup.
Counts unchanged: **729 Implemented / 4 Partially / 0 Not implemented**.

## Remaining / honest limits

- Web search with no provider key fails slowly here (p50 10.4 s to a
  502). Sandbox network is not the laptop's, but a shorter plain
  fail-fast when no provider is configured is worth a future batch.
- `/openapi.json` generation 12.9–16.3 s / 2.32 MB — dev-only surface,
  recorded only.
- Artifacts panel not opened as a UI surface this pass; artifacts API
  routes were in the GET sweep only.
- Timings taken while the milestone suite + local-model worker ran in
  parallel; quiet-machine numbers will be better. No single green
  full-suite run is claimed from this worker (milestone owns that).
- Live providers, real mailbox, real phone, and the mini local model
  were not exercised here (parallel worker / no keys); mock provider
  only for chat latency. Chat is not claimed fixed on Abhishek's laptop
  until his retest after the next push/pull.
- A second login appears to rotate/invalidate the first session token
  (observed 401 after re-login) — consistent with single-owner session
  behaviour; recorded, not changed.
