# P16-PERF-STRESS — measured scale wins + honest edge failures (Phase 16)

Branch `phase16/perf-stress`, base `1f35f0e8`. Counts unchanged:
729 / 4 / 0. Language held, flagged decisions untouched, no
push/packaging/merge. No route/table/Alembic/frontend change;
first-load stays 451,191 B gz (budget <455,000; no frontend file
touched, `test_opt8_frontend_perf` green). Shared machine, so CPU
medians + byte counts are quoted, not wall times, except fsync.

## Profiled first (seeded, before)

- **Artifact versions**: 300 versions x ~119 KB content (the diff
  cap is 128k chars). Old list query loaded every version's full
  content to report `len(content)`: **154 ms CPU, ~36 MB of text
  into Python** per call. SQL `length(coalesce(content,''))`:
  **36 ms, no content rows**, sizes byte-identical including
  unicode (`length()` on TEXT counts characters, like `len(str)`).
- **Image compare**: 12 MP diff, per-pixel Python loop
  **709 ms** vs `histogram()` **7 ms**, identical changed count.
- **Pixel bomb**: a solid 12000x9000 (108 MP) PNG is **337 KB** on
  disk and decodes to ~324 MB RGB. The vision-batch ops enforced
  the 40 MP weak-laptop cap (`_open_image`); upscale, border-mask,
  feather-mask, remove-background and compare did not. Upscale
  also multiplied: factor 4 on 32 MP = 512 MP output.
- **SQLite commits**: 200 single-row commits on this disk,
  WAL + default FULL synchronous = **4,686 ms (23 ms/commit)**;
  NORMAL = **8.6 ms (0.04 ms/commit)**. Sangam commits per chat
  turn/audit/usage row.
- **Analytics**: 60k `message_sent` events, Python JSON scan
  518 ms; SQL `json_extract` aggregation 429 ms but raises
  `malformed JSON` on one corrupt row (current Python path
  tolerates it) — **measured, not landed**. Composite
  `(user_id,event_type,created_at)` index made the seeded scan
  slower (259 -> 337 ms, random property-page access) — **not
  landed**. Cache/temp/mmap pragmas: no win on the seeded LIKE
  scan (23.1 -> 25.5 ms) — **not landed**.
- Verified already-good, unchanged: chat list/history paging,
  files/email search (P15 opt-in FTS), provider model list
  (concurrent, 2 s probe timeout, incomplete set reported),
  calendar/eval/chat import caps, spreadsheet caps, prompts
  `parse_variables` (500 x 5 KB = 9.7 ms).

## Findings fixed (failing-first: 5 of 6 new tests failed pre-fix)

1. **Artifact version list** (`artifacts_routes.list_versions`):
   size via SQL `length()`, content never loaded. Same response
   shape/order (newest first).
2. **kb-status honesty + event loop** (`knowledge_routes`): the
   whole-index Chroma scan ran synchronously in the async handler
   (large library froze every other request) and an unreachable
   store (`list_chunk_file_ids() is None`, whose docstring says
   the caller must fail loudly) was reported as "0 indexed /
   everything unindexed". Now `run_in_threadpool` + honest 503
   ("files are unchanged"); empty-but-reachable still 200 zeros.
   No frontend caller exists, so no UI shape change.
3. **Pixel cap on every local image op** (`image_ops`): one
   `MAX_LOCAL_PIXELS` (40 MP) + `_check_pixel_cap`, enforced
   before decode in upscale (input AND output), border-mask
   (input + canvas), feather-mask, remove-background, compare
   (both images). Plain-language `UnsupportedOp` (422), same
   message as the vision ops. Compare counts via histogram and
   no longer re-opens the second image for its size.
4. **Deeply nested JSON** (`RecursionError` -> honest error, the
   P12/P15 pattern): public workflow webhook 400 (parse precedes
   auth, so this was an unauthenticated 500), both MCP endpoints
   JSON-RPC parse error, eval-suite JSONL import 422 naming the
   line ("JSON is nested too deeply"), eval `_loads` fallback.
5. **Analytics fallback window** (`analytics/stats`): count +
   `deque(maxlen=10)` instead of retaining every fallback entry
   in the window to report count + last 10. Exact same output,
   corrupt-row tolerance kept (tested).
6. **SQLite synchronous opt-in** (`database._sqlite_synchronous`):
   decision (delegated, recorded here) — durability stays the
   default; `SANGAM_DB_SYNCHRONOUS=normal` is an explicit operator
   opt-in for weak laptops (WAL+NORMAL cannot corrupt and loses
   nothing on app crash; power loss may roll back the last
   transaction(s)). `full` pins the default; junk values are
   ignored, never interpolated into SQL. No silent data-loss
   trade was made for speed.

## Evidence

- New `tests/test_p16_perf_stress.py` (6): versions sizes exact
  (empty/unicode/50k) + captured SQL uses `length(`; kb-status
  503 vs 200; pixel cap on all five ops + upscale-output bound +
  small-image behaviour/compare numbers unchanged; deep JSON on
  webhook/MCP/eval-import; analytics 50 fallbacks exact window +
  corrupt row; synchronous parsing (default None, normal/full,
  junk ignored).
- Neighbours isolated, all green: p16 + analytics x2 + eval
  suites + media1 **38 passed**; mem1-depth + agent-MCP +
  phase3 workflows + phase1 runs/artifacts **41 passed**;
  opt8 frontend perf (first-load budget) + p15 perf **21 passed**.
  One combined run failed only with `database or disk is full`
  (/dev/shm filled by parallel Phase 16 batches + this batch's
  own 84 MB profile DB, since removed) and passed on re-run.
- Ruff: no new findings in touched files (counts at base per
  file); new test file clean.

## Honest leftovers

- `length()` still reads overflow pages (36 ms at 300x119 KB);
  a stored `size_chars` column would need a migration + every
  `ArtifactVersion` write site — not worth it at this scale.
- Analytics scan remains JSON-parse-bound (~0.5 s at 60k events
  in-window); SQL aggregation was rejected on corrupt-row
  semantics, not speed.
- NORMAL synchronous is env-only (pool/FTS precedent), no
  Settings toggle; default remains FULL.
- kb-status still scans the whole index per call (now off the
  event loop); a per-file chunk count table would be a schema
  change for a status endpoint with no frontend caller.
- No browser probe (subagent has no live browser); nothing
  frontend-facing changed.
