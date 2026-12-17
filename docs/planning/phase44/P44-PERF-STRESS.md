# P44-PERF-STRESS — crew conditional poll, one-serialisation polls, static gzip cache concurrency (Phase 44)

Branch `p44-perf`, base `55209769` (Phase 43 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held (i18n catalogue untouched),
flagged decisions untouched, no push/packaging/merge. No route,
tool, table or Alembic change; one existing GET gained a
conditional response. First-load text unchanged at **440,908 B gz**
(52 files, budget <455,000 not raised; the touched JS is the lazy
Runs tab). Shared throttled VM with the other Phase 44 batches:
wall figures are interleaved medians/mins as labelled, byte/count
figures exact. P43 work (lazy settings schema, single-flight
phone polls, crew rerun exactly-once) not repeated; its leftovers
taken up here: the remaining unconditioned poll and request
behaviour under concurrency.

## 1. Crew detail poll: conditional + single-flight

The Runs tab polls a running crew's detail every 5 s. It was the
last poll shipping its full payload every tick: every worker's
result plus captured diff (25,278 B on the 4-worker fixture in the
tests; real crews with larger diffs ship more), and the tab
re-rendered on every answer, churning review-note drafts and
focus (captured/restored each time) even when nothing had changed.
On a link slower than 5 s, polls also stacked.

- `GET /crew/runs/{crew_id}` now answers through
  `conditional_json` (P40 pattern; direct callers still get the
  plain dict): unchanged crew → **304 / 0 B**.
- The tab sends a per-crew ETag (opening another crew starts
  unconditional), keeps its render untouched on 304 — drafts and
  focus are never churned — and the 5 s poll is single-flight.
  Explicit loads (open, after review note, after cancel, retry)
  still run immediately; a changed crew always answers 200 in the
  same response, so freshness is unchanged.
- **Modelled counts** (deterministic interval/latency model, 60 s
  window): at 7 s latency, 13 stacked requests → 7 single-flight.
  Steady-state body bytes for an unchanged crew: ~303 KB/min
  (12 × 25,278 B fixture) → 0 B/min after the first answer.
- Stress bounds pinned: 100,000-char crew id → plain 404; another
  owner's crew → 404 (no existence leak).

## 2. conditional_json: serialised once, not twice

Every conditional poll answer (settings 30 s, approvals 15 s,
plan 60 s, background turns 3 s, runs live, team monitor,
data-analysis, media jobs, ambient, now crew) paid two full
serialisations: canonical `sort_keys` dumps for the ETag, then
`JSONResponse` dumps for the body — including on 304s, where the
body was built and thrown away.

- The canonical bytes are now the wire bytes: one dumps
  (sorted keys, compact, non-ASCII unescaped as before), hash
  those bytes for the ETag, serve those bytes. The validator is
  strong over the exact representation; insertion order no
  longer matters.
- **Measured interleaved** (9–11 pairs, least-contended minima
  under parallel-batch load, medians in the same direction):
  settings-shaped payload (4,087 B) 0.088 → 0.059 ms; crew-shaped
  (25,278 B) 0.400 → 0.228 ms per answer — roughly a third less
  CPU on every poll answer and every 304.
- Behaviour preserved: plain dict for direct callers,
  `private, no-cache`, NaN still refused (`allow_nan=False`, as
  `JSONResponse` did), non-serialisable values still fail loudly.
  ETag values changed with the canonical form; clients hold them
  opaquely, so the only cost is one full body after upgrade.
- Stress bound pinned: >1 MB payload hashes and 304s exactly.

## 3. Static gzip cache: exactly-once compression, exact accounting

Cold first load is concurrent by design (~52 assets at once,
phone + desktop, overlapping reloads), but the bounded gzip cache
in `frontend_static` was unlocked. Every concurrent request for
one file compressed it again at level 9 and added its bytes to
the accounting again.

- **Measured at base** (8 threads × 80 JS files, barrier start,
  5 interleaved pairs against a verbatim copy of the old logic):
  accounted bytes drifted **+1.9 to +2.9 MB over the 0.85 MB
  actually cached** every trial, so the 16 MB bound's clear-all
  eviction fired with only ~3 MB really held and warm reloads
  re-paid level-9 compression; wall median 1.277 s.
- Now one compressor per file (in-flight event; waiters share the
  result), compression still outside the lock so different files
  compress in parallel, accounting moves only under the lock,
  and a failed compression (file vanished mid-read) releases its
  waiters to retry and raise their own plain error.
- **Measured after:** drift **0 in every trial**, wall median
  **1.017 s** (same interleaved pairs; ranges overlap under load,
  so the exact claims are the drift and the eliminated duplicate
  compression, not the wall ratio).

## 4. Ops strip + cache-policy decision

- Ops strip (15 s, `/ops/resources`): single-flight on slow
  links (modelled at 20 s latency: 5 → 3 requests/min) and an
  identical rounded render is not repainted. No ETag: CPU/memory
  percentages change most ticks, so a validator would rarely
  304 — the saving here is requests and paint, not bytes.
- **`max-age`/SWR: declined again, deliberately.** Static assets
  are `no-cache` + ETag (304 revalidation) because hand-bumped
  `?v=` strings lag real changes and a freshness window after a
  pull ran new index.html against stale JS (WB-STARTUP). Polls
  are `private, no-cache` + ETag for the same reason: a 304 is
  one small request, and any `max-age` trades that for stale
  approvals/settings/runs on the phone. Request count is bounded
  by single-flight instead; freshness is never the currency.

## 5. Cold start / first load: measured, flat

- First load 440,908 B gz before and after (52 files; largest
  deferrable slices remain chat-core and the held i18n catalogue
  at 34,032 B gz — not deferrable without splitting the heart of
  the app or lifting the language gate).
- `backend.main` import, 3 fresh processes under parallel-batch
  load: 7.5 / 4.2 / 7.1 s wall — load-dominated, no saving or
  regression claimed (added imports: `threading` and the already
  loaded `conditional_json`/`Request`).

## 6. Evidence

- New `tests/test_p44_perf_stress.py`: **6 passed** — canonical
  bytes = hashed bytes = wire bytes (sorted, unescaped,
  order-independent validator, changed → 200), stress bounds
  (>1 MB payload 304, NaN/non-serialisable refuse), crew poll
  200 → 304/0 B → changed-200 with plain-dict direct call and
  huge-id/other-owner 404s, Runs-tab wiring pinned, static cache
  8-thread cold load (byte-identical gzip per file, exact
  accounting, bound honoured, nothing left in flight), vanished
  file releases waiters and retries cleanly.
- Neighbours: P40 + P41 + P42 + P43 perf + P12 perf **42
  passed**; crew mode + P9 + P11 perf + WB-startup **52 passed**.
  All via `run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/p44perf`.
- Frontend: `check_frontend_modules.mjs` **157/157 parse +
  link**; `node --check` clean on `runs.js`. Ruff: new test,
  `conditional_json.py`, `crew_routes.py` clean;
  `frontend_static.py` 1 finding = base count (pre-existing
  PLR0911 in the untouched `static_file_response`).
- No browser probe in this batch (subagent has no live
  browser): polls and static serving are pinned unit/HTTP-level;
  real desktop/phone retest is the milestone's and Abhishek's.
  Mobile latency is not claimed perfect from these numbers.

## 7. Honest leftovers

- The crew ETag is a content hash, so an unchanged 304 still
  costs one serialisation + hash of the payload server-side
  (now exactly one, §2) — a version-stamp validator would need
  every workers_json writer to bump a counter reliably, which
  is a wider change than this slice.
- Static cache eviction is still clear-all at 16 MB; with exact
  accounting it now fires only when 16 MB is really held, but a
  working set larger than that would still thrash. First-load +
  lazy modules are far below it today.
- Plan-usage pill (60 s, already conditional) and settings sync
  (30 s, already guarded) were left as-is; the remaining
  unconditioned periodic fetch is the ops strip, handled in §4.
