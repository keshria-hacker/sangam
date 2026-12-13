# P11-PERF — Performance margins (measured only)

Branch `p11/perf`, base `3dd8df8e` (wave-1: ART/PALETTE/OFFICE/DESIGN).
Counts unchanged: 729 / 4 / 0. No push. Coordinator consolidates
RESUME/CODEX/ARCHITECTURE/CHANGELOG. Machine was loaded by parallel
batches (RAM ~0.7 GB free at start), so wall times are medians and
CPU time is quoted where it matters.

## Re-measurement on base HEAD (before)

| Surface | Measured | Prior claim |
|---|---|---|
| `import backend.main` CPU (3 runs) | 3.95 / 4.01 / 5.95 s (median 4.01) | ~4.32 s |
| Idle RSS after import | 144–145 MB (1,260 modules) | 144.3 MB |
| RSS after lifespan + requests (TestClient) | 186 MB peak | — |
| First-load text wire (index+CSS+48-module JS graph+vendor, gzip-6) | 507,125 B gz / 1.90 MB raw | ~0.48 MB |
| `/health` direct ASGI, median of 50 | wall 10.93 ms, CPU 7.57 ms | 0.75 ms CPU/req (not reproduced — see below) |
| Recall scoring, realistic pool | 50→2.1 ms, 200→6.0 ms, 500→18.5 ms CPU | 65 ms at 5k memories (pool is bounded, so this is consistent) |
| Gateway | not re-measured (needs a live/mock provider leg; path untouched except DB pooling below) | ~96 ms |

Wave-1 lazy checks — all confirmed 0 bytes in first load:
poster TTFs (Inter/Sora/JetBrainsMono `*-latin.ttf`, 252,676 B total)
are backend PIL export fonts, referenced by no CSS/JS/index;
64 artwork variants (6.18 MB) are picker/background-lazy;
workflows/spreadsheet/slide-editor/poster JS are outside the
48-module static graph (palette contributes only the 872 B
`builtin_contributions.js`). All JS on disk: 156 files / 7.09 MB raw.

Import profile (`-X importtime`, inflated): breadth-bound as known —
`backend.api` cumulative dominates; no pandas/numpy/chromadb/torch at
import. Largest self-times were route modules (hook_monitor,
preferences/workflows routes), i.e. FastAPI/pydantic registration,
already attacked by P10-PERF field caches. No safe import win found.

## Root cause found: SQLite NullPool

`/health` was slow because every DB session opened a brand-new
aiosqlite connection (thread spawn + file open + pragmas):
connect+`SELECT 1` median 1.83 ms (5.38 ms under load) vs 0.35 ms
pooled; pool checkout alone 4.76 ms under load. NullPool had no
recorded rationale (inherited from an old rebase). This taxed every
request and chat turn, not just health.

## Wins landed

1. **DB connection pooling** (`backend/database.py`): file-backed
   SQLite gets `pool_size=5, max_overflow=10, pool_timeout=30`;
   in-memory URLs keep NullPool (pooled connections would be
   separate empty DBs). Kill switch: `SANGAM_DB_POOL=0`
   (also `off`/`null`/`false`/`no`) restores NullPool.
   `reset_engine_for_testing()` already disposed the engine, so
   test DB teardown is unchanged. FK/WAL pragmas still run per
   physical connection (pinned by test).
2. **Lazy highlight.js** (`shared/markdown.js` `ensureHighlight`,
   KaTeX/Mermaid pattern): was the last eager vendor script
   (127,489 B raw / 43,031 B gz). Now fetched on first supported
   code block (chat + artifact code preview), upgraded in place;
   plain code is the failure fallback, and a block the reader
   switched to line numbers is never flattened by late highlighting.
3. **Static gzip level 6 → 9** (backend same-origin + port-5500
   server): compression is cached per file version, so ~10% extra
   one-time CPU (0.36→0.40 s across the 54-file first-load set)
   buys −2,685 B on every load.

## After

| Surface | Before | After |
|---|---|---|
| First-load text wire (gzip) | 507,125 B | **462,045 B (−8.9%)** |
| `/health` direct ASGI median | wall 10.93 ms / CPU 7.57 ms | **wall 1.83 ms / CPU 1.98 ms** |
| DB connect+`SELECT 1` median | 1.83 ms | **0.35 ms** |
| 20 concurrent DB writes | 144 ms | 74 ms |
| Import CPU / idle RSS | 4.01 s median / 144 MB | 4.30 s (loaded machine) / 144 MB — unchanged, as expected |

Fonts a browser additionally fetches on first paint (unchanged):
Inter 48,256 B, Sora 25,284 B, fa-solid 156,496 B woff2
(fa-brands/regular/JetBrains only if used).

## Not done / leftovers (honest)

- **i18n catalogue** is 149,538 B raw / 34,783 B gz of first load —
  the single biggest remaining lazy candidate. Splitting English
  from the other 24 packs would flash English on the welcome screen
  for non-English users (language work is held by Abhishek), so it
  was not landed. Revisit with a stored-language preload.
- **Font Awesome** CSS (22.5 KB gz) + fa-solid woff2 (156 KB) would
  need subsetting — risky against dynamic icon names; skipped.
- **Brotli** would beat gzip-9 by ~15% on text but is not in the
  venv/requirements; adding a dependency for it was out of scope.
- Import remains breadth-bound (~4 s CPU); next lever would be
  lazy router registration, an architecture change — not proven
  safe here.
- Gateway latency not re-measured (no provider leg); DB pooling
  should help its auth lookup, unclaimed.

## Tests

- New `tests/test_p11_perf.py` (6): pool kwargs file/memory/kill
  switch, pooled connection reuse + FK pragma + 20 concurrent
  writers, lazy-highlight pins, first-load budget (<480,000 B gz,
  measured 462,045) + wave-1 assets stay lazy, gzip-9 both servers,
  static gzip roundtrip + 304.
- Updated pins: `test_opt8_frontend_perf.py` (highlight lazy),
  `test_stab8_vendor_libs.py` (eager vendor refs 4→3).
- Runs (isolated, `--cached-embeddings --scratch-dir /dev/shm/p11-perf`):
  p11_perf+opt8 22 passed; stab8+startup+opt3+p11+opt8 39 passed;
  p9_perf+p5_b+p10_field_cache+stab8 39 passed + 1 pin failure
  (the 4→3 ref count, fixed and re-proven in the 39-pass run);
  test_auth 88 passed (DB-heavy neighbour under pooling).
