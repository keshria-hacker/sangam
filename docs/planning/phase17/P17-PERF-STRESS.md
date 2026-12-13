# P17-PERF-STRESS — performance margins + stress/edge (Phase 17)

Branch `phase17/perf`, base `4be7255a`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/table/Alembic/frontend change; first-load unchanged
(451,896 B gz, budget <455,000; no frontend file touched). Shared
machine, so CPU medians are quoted, not wall times.

## Profiled first (seeded, before)

The four Phase 16 recorded leftovers, measured:

- **Calendar search resolves every match**: resolution walked a
  recurring series from its first day. Daily since 2016 = 17.8 ms
  per series, weekly 3d/wk since 2016 = 8.3 ms, finished
  2016–2018 daily = 5.1 ms; a search resolving 2,000 matches with
  200 old daily series = 3,835 ms. Worse, a daily series older than
  the 20,000-step cap (since 1900) silently resolved to 1954.
  Window expansion paid the same walk (12.4 ms for a 30-day window).
- **kb-status scans whole index per call**: 30k chunks = 908 ms per
  call. A `where file_id $in own` scan was SLOWER when the caller
  owns everything (2,457 ms; 112 ms when owning 30/300 files) —
  single-person scale means own ≈ all, so filtering is not the win.
  `collection.count()` = 3.6 ms.
- **Memory ranked-search paging re-runs recall per page**: scope=all
  ran 3 recalls (personal+project+chat) per page. Project with no
  project_id provably returns [] (`memory_in_scope` requires the
  id); chat with no context chat returns exactly the personal
  candidate set (chat records need their chat_id, project records
  fail both, personal passes both — same pool, same scoring).
  Query embedding was already LRU-cached; each recall still pays
  probe + vector query + hybrid pool fetch/score.
- **Analytics scan JSON-parse-bound**: 60k events, Python scan
  338 ms (partial aggregation) / 720 ms (full add-x3 aggregation).
  Guarded SQL (`json_valid` + `json_extract`) = 206 ms partial, but
  full replication must match `_number` semantics exactly (bool
  rejection, 2^53 bounds, NaN/Infinity that Python's json accepts
  and SQLite rejects, fallback window) — measured again, still not
  landed. Extract-once aggregation: 720 -> 611 ms.

Stress/edge hunt findings:

- **Redaction regex hangs**: the PII e-mail pattern is quadratic on
  a long run with no `@` (10k chars = 119 ms, 50k = 3.4 s) and it
  runs on EVERY log record (log_redaction filter) plus error/audit
  boundaries. Phone pattern: "12 " digit groups 12k chars = 1.3 s.
  `memory/defense` shared the e-mail pattern: retain-time scan of
  50k chars = 3.1 s (also project-pack secret scrubbing).
- **Document-edit zip bomb**: `edit_document` inflated members
  unbounded — a 49 KB docx declaring 50 MB of XML was parsed whole
  (710 ms); the 8 MiB body cap still allows declaring gigabytes.
  Extraction (`document.py`) and package install already guard this;
  edit did not. XML entity expansion was probed: ElementTree does
  not expand the crafted entities (no-op), no fix needed.
- Verified already-good, unchanged: corrupt analytics rows tolerated
  (pinned), deep JSON (P16), package zip guard, chat paging.

## Findings fixed (failing-first: new tests failed pre-fix)

1. **Calendar arithmetic skip-ahead** (`calendar_events`): daily/
   weekly generators skip to a caller floor with `produced` set to
   the exact pre-skip candidate count, so count/until/exdate
   semantics are identical to walking (pinned against the
   `SANGAM_CALENDAR_SKIP=0` kill switch across freq/interval/count/
   until/exdates/DST zones, next-or-last + window expansion).
   Finished series keep enough trailing periods to yield the last
   non-excepted occurrence. Step cap now counts iterated candidates
   only, so pre-1972 daily series resolve to their true next
   occurrence instead of a cap-truncated past date (documented
   semantics improvement). After: daily-since-2016 17.8 -> 0.045 ms,
   200 old daily series 3,835 -> 5.0 ms, expand 12.4 -> 0.95 ms.
   Monthly/yearly still iterate (century of months ≈ 1,200 steps).
2. **kb chunk-count cache** (`rag.list_chunk_file_ids`): served
   only when no in-process mutation since the scan (generation
   bumped BEFORE mutating in `index_document`,
   `delete_document_chunks`, reset/close) AND `collection.count()`
   still equals the scanned total. Repeat kb-status: 908 ms scan ->
   3.6 ms count check at 30k chunks. Kill switch
   `SANGAM_KB_COUNTS_CACHE=0`. Residual, documented in code: an
   external same-total swap is undetectable (single-process app;
   the prune script is a fresh process and always scans).
3. **Memory search recall dedup** (`memory_routes`): scope=all
   recalls personal only (+project when a project is named) —
   identical merged ranking/paging/has-more, 3 recalls -> 1 per
   page. Explicit scopes unchanged. Ranked paging still re-runs
   recall per page (scores can shift if memories change between
   pages) — that leftover stands, now at one recall per page.
4. **Analytics extract-once** (`analytics/stats`): five numbers
   extracted/validated once per row, aggregated into totals +
   provider + provider/model via `add_values`. Exact-output pinned
   incl. corrupt row, bool-as-number, negative cost, first-text
   rules, fallback window.
5. **Redaction patterns bounded** (`response_events`,
   `memory/defense`): e-mail pattern anchored with a lookbehind at
   the local-part run start (same matches, incl. >64-char local
   parts); phone group repetitions {2,} -> {2,5}. After: 50k run
   3.4 s -> 16 ms, defense scan 3.1 s -> 13 ms, digit groups
   1.3 s -> 29 ms. Real e-mail/phone/secret still redacted (pinned).
6. **Document-edit zip guard** (`skills/docgen`): central-directory
   check before inflating — >2,000 members or >64 MiB uncompressed
   refused with a plain-language ValueError (400 at the route),
   same budget as document extraction. Normal edits unchanged.

## Evidence

- New `tests/test_p17_perf_stress.py` (10 passed): calendar
  skip-vs-walk equivalence matrix + pre-1972 correctness + scale
  timing; kb cache hit/invalidation (mutation, count change, kill
  switch) + unreachable-still-None; memory scope=all recall scopes
  + paging exact; analytics exact fixture; redaction/defense timing
  bounds + still-redacts; docx/xlsx bomb refusal + normal edit.
- Neighbours isolated, all green: calendar + analytics x2 +
  redaction + orphan-chunks **41 passed**; P16 perf-stress +
  P16 leftovers + P3-52 skills + memory-plus **67 passed**.
- Ruff: new test file clean; touched backend files at base counts
  (rag PLW0603 noqa'd to the `_collection` precedent).

## Honest leftovers

- Analytics scan remains JSON-parse-bound (~0.6 s at an unrealistic
  60k events in-window); SQL aggregation rejected on exact-semantics
  risk, not speed, for the second phase running.
- Memory ranked-search paging still re-runs recall per page (one
  recall now, not three); a snapshot cursor would change semantics.
- kb cache cannot see an external same-total swap; kill switch
  exists. A per-file chunk-count table remains a schema change for
  a status endpoint with no frontend caller.
- Calendar monthly/yearly series still walk from series start
  (measured ≤0.9 ms at a century); daily/weekly are the hot shapes.
- No browser probe (subagent has no live browser); nothing
  frontend-facing changed.
