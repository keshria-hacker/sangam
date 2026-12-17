# P48-PERF-STRESS-DOCS — startup column scan, telling poll conditional (Phase 48)

Branch `p48-perf`, base `f2efba2e` (Phase 47 COMPLETE). Counts
unchanged: 729 / 4 / 0. No route, tool, table, setting or Alembic
change; the telling strip is lazy, so first-load is unchanged at
**448,426 B gz / 52 files** (re-measured with the P43 gzip walk;
budget 455,000 not raised, 6,574 B headroom). Language held,
flagged decisions untouched, no push/packaging/merge. Measured
first on the shared throttled VM: statement counts exact, wall
figures are interleaved A/B medians as labelled. Prior poll work
(P39–P46 conditional/single-flight/hidden-aware polls) audited,
not repeated — the one always-on poll that was not conditional
was the new P47 telling strip.

## Profile (before)

- Cold import `import backend.main`: 4.27 s first run, then
  3.12 s / 2.89 s (`-X importtime` cumulative). Diffuse: no single
  module dominates self-time (backend.models ~160 ms, then dozens
  of `*_models` at 15–64 ms, FastAPI/SQLAlchemy/httpx framework
  cost). No honest single lazy-import win left at this layer.
- `init_db` on an existing database: **407 statements**,
  median ~145 ms. Breakdown: `create_all` checkfirst 179
  statements / ~55 ms, `_add_missing_columns` **201 statements /
  ~76 ms**, `ensure_perf_indexes` 26 / ~9 ms,
  `_rebuild_provider_keys_pk` 1. Fresh-database `init_db`
  ~1.36 s (creates 185 tables).
- Telling digest poll (50 pending info, all already shown):
  3 statements including an UPDATE rewriting all 50 rows, and a
  19,868 B body shipped every 60 s, forever, per open tab/phone.
- First-load eager graph top weights: style.css 81,978 B gz,
  chat.js 66,499, i18n_catalogue.js 34,032 (all 25 language packs
  eager behind a synchronous `t()` contract — see leftovers),
  markdown.js 31,667, message_view.js 30,161.

## 1. Startup: one joined column scan instead of 200 PRAGMAs

`_add_missing_columns` read `PRAGMA table_info` per explicit
table plus per metadata table (185) on every startup, and
attempted explicit ALTERs even for tables that do not exist
(they could only fail). It now takes one
`sqlite_master JOIN pragma_table_info` scan, updates the map as
ALTERs land (so the generic backstop sees explicit additions
exactly as the old re-read did), skips explicit entries for
absent tables (create_all owns new tables — the generic pass
already skipped them), and falls back to the old per-table
PRAGMA reads if the joined scan itself fails (mocked connection /
ancient SQLite), so upgrade behaviour is unchanged.

Interleaved A/B, same existing-DB fixture, 3 rounds alternating
Phase 47 tree / this tree, median of 7 each:
`_add_missing_columns` **201 → 2 statements**, medians
272/182/75 ms → 13/8/13 ms. Whole `init_db` on the existing
fixture: **407 → 208 statements**, median ~145 → ~96 ms
(noisy VM; the statement count is the exact claim).

## 2. Telling poll: read-only once shown, conditional on the wire

- `digest()` rewrote every deliverable row's `shown_count` on
  every poll and the route committed — a write transaction a
  minute forever. `shown_count` is read nowhere except as the
  fresh/seen boolean (not in `event_out`), so only never-shown
  rows are now marked (0 → 1) and flushed only when any exist.
  Every payload field, including `fresh_count`, is identical;
  the stored count caps at 1 instead of counting polls (stated
  plainly: that counter was unobservable in any API).
- `GET /telling` now answers through `conditional_json` (P40
  pattern): unchanged digest → 304/0 B. A pending speak sentence
  always answers in full, so a failed voice attempt still
  retries next poll exactly as before. The strip sends
  `X-Sangam-If-None-Match`, keeps its render on 304, and drops
  the etag on both ack paths so the post-ack fetch is in full.
- Measured, same 50-pending fixture, interleaved: digest
  **3 → 2 statements** (UPDATE gone), medians 8.5/14.1/5.6 ms →
  5.2/4.4/3.4 ms; unchanged wire body **19,868 B → 0 B** (304).

## 3. Stress / boundary (hot path: telling digest)

New `tests/test_p48_perf_stress_docs.py` (**7 passed**):
legacy-DB upgrade in one scan (explicit `locked`/`memory` +
generic `summary` all land; second run is the scan only),
digest fresh→seen payload stability + etag rotation + 304 +
ack-then-full-body, read-only poll statement pin, speak-pending
wildcard-conditional still 200, and concurrency stress — 12
simultaneous digest polls (desktop + phone) racing 8 acks over
40 pending + boundary rows (`deliver_after == now` deliverable,
held row held): no lock errors, no lost acks, exact final
count. No defect found in the race itself; the write-per-poll
and unconditional body above were the defects. (Fixture note:
quiet hours are switched off in the seeds so the tests are
time-of-day independent.)

Neighbours: P47 telling + P43 perf/first-load + P9 backend
quality **26 passed**; docs/routes drift **3 passed**. All via
`run_isolated_tests.py --cached-embeddings --scratch-dir
/dev/shm/p48perf`. Ruff: new test clean; the three touched
backend files carry 66 findings at base, 65 after (no new).
No browser probe (subagent has no live browser): strip etag
behaviour is pinned statically + HTTP-level; real desktop/phone
retest is the milestone's and Abhishek's. Mobile latency is not
claimed perfect from these numbers.

## 4. Docs accuracy sweep

Secondary pointers re-measured against the tree
(`scripts/count_docs_numbers.py`: 111 route modules, 1,339
endpoint rows, 185 tables, Alembic 69, 160 frontend JS,
29 feature tabs; first-load walk 448,426 B gz). ALL_IN_ONE,
TEST_EVIDENCE, UI_SIMPLIFICATION, AUDIT/STUDIO frozen notes,
REPO_COVERAGE and docs/DESIGN already carry the Phase 47 shape.
One stale pointer fixed: `docs/OPERATOR_RUNBOOK.md` head said
"Phase 46 complete … Phase 45–46 local only" over Phase 47
numbers — now Phase 47 / 45–47 (pinned in the new test).

Central-doc corrections for the coordinator (not edited here,
per batch rule): this batch adds one top-level test file, so
the measured shape moves **663 → 664 test files (657 → 658
top-level)** wherever RESUME/CODEX/CHANGELOG/ARCHITECTURE/README
heads cite it at Phase 48 consolidation. Routes (1,339), tables
(185), Alembic (69), settings (177), tools (78), frontend JS
(160) and first-load (448,426 B gz) are unchanged by this batch.

## 5. Honest leftovers

- `create_all` checkfirst is now the largest startup slice
  (179 statements / ~55 ms). Restricting it to missing tables
  would change index-creation behaviour on existing tables;
  needs its own design, not a drive-by.
- `ensure_perf_indexes` still issues 26 statements per startup,
  including DROP TRIGGER/TABLE IF EXISTS for the two opted-out
  FTS surfaces every time (~9 ms total; small).
- i18n_catalogue.js (34,032 B gz, third-largest eager module)
  ships all 25 packs eagerly. Splitting per-language packs
  behind lazy load would change the synchronous `t()`/setLang
  contract and first-paint language behaviour, and language
  work is held by the owner — recorded, not done.
- Digest payload lists every pending info event (strip shows a
  count); the 304 removes the wire cost, but server-side
  serialisation still scales with pending count. Capping the
  list would change the API shape.
- Cold import (~2.9–3.1 s warm-cache here) is diffuse framework
  + model-module cost; no single deferral measured worthwhile
  in this batch.
