# P43-PERF-MOBILE-STRESS — lazy settings schema, single-flight phone polls, crew rerun exactly-once (Phase 43)

Branch `p43-perf`, base `155e4657` (Phase 42 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held (i18n catalogue untouched),
flagged decisions untouched, no push/packaging/merge. No route,
tool, table or Alembic change; OpenAPI unchanged (the P42 pin —
served body 2,330,785 B — passes in the neighbour run below).
Frontend JS 156 → 157 modules (the generated core). Shared
throttled VM with the other Phase 43 batches: wall figures are
interleaved medians as labelled, byte/count figures exact. P42
work (search deadline/cooldown/singleflight, cached OpenAPI,
conditional data-analysis/motion polls) not repeated; its
leftovers taken up here: first-load headroom ~2.1 KB and phone
request behaviour, plus the crew rerun token read-modify-write.

## 1. First load: settings schema is lazy, generated core is eager

Measured at base: first-load text **452,886 B gz** (52 files,
budget <455,000, headroom 2,114 B). The eager graph pulled the
whole settings schema (55,127 B raw / 15,660 B gz — every label,
description, category and option label for 172 settings) through
three importers that need almost none of it: `settings_store`
(defaults + validation), `appearance` (the key list),
`popovers` (output-style labels).

- New generated `js/shared/settings_core.js` (10,813 B raw):
  `[key, type, default, optionValues]` rows, `OUTPUT_STYLE_OPTIONS`,
  `SETTING_KEYS`, `getDefault`/`getAllDefaults`/`hasSetting`/
  `validateSettingValue` (Map lookup instead of a 172-row `find`
  per validated key). Derived by
  `scripts/generate_settings_core.mjs` from the schema, which
  stays the single source of truth and re-exports
  `OUTPUT_STYLE_OPTIONS` from the core; the schema itself now
  loads lazily with the Settings page (its remaining importers
  are all Settings-page modules). Tests pin core ≡ schema for
  all 172 settings (key/type/default/option values, every
  default validates, wrong types/unknown keys/select values
  refuse) and `--check` fails on drift, so adding a setting
  without regenerating fails loudly.
- Array defaults are copies now (`requireApproval`): mutating a
  defaults object can no longer poison later resets — pinned.
- **Measured after: 440,586 B gz (−12,300 B, −2.7%), headroom
  2,114 → 14,414 B**, same 52 eager files (core replaces schema,
  request count unchanged — probe below). Budget not raised.
  Module compile (V8 `SourceTextModule`, 7 interleaved pairs ×
  200 reps): median core 0.562 ms vs schema 2.091 ms on this VM;
  a phone CPU is slower, so only the direction is claimed.

## 2. Mobile polls: single-flight on slow links

The conditional (ETag) polls from P40–P42 still stacked: when a
phone link is slower than the poll interval, every tick fired
another overlapping request and answers could render out of
order. Now one check in flight per poll:

- Data-analysis run poll (1 s), motion render watcher (2 s):
  ticks during a check are skipped; the next tick after it
  finishes re-checks (terminal state seen at most one interval
  later than the stacked version's fastest answer).
- Chat background-turns poll (3 s): one check per chat; a chat
  switch still checks immediately, and a generation counter
  drops stale answers (etag, render and timer) — including the
  A→B→A switch the old active-chat check could not see.
- Approvals strip refresh (live-event burst + 15 s fallback): a
  forced refresh arriving during a check replays exactly once
  after it, so no approval is missed and no burst multiplies
  requests.
- **Modelled counts** (deterministic interval/latency model,
  60 s window): data-analysis at 2.5 s latency 61 → 21 requests
  (max 3 concurrent → 1); motion at 5 s latency 31 → 11;
  chat background at 7 s latency 21 → 7. At latency below the
  interval behaviour is identical to before.

## 3. Crew rerun: exactly-once per worker, atomic spend

P41/P42 leftover, worse than recorded: two concurrent reruns of
the same worker ran two agents in the **same worktree**, and
spend was written as `stale_row.tokens + worker.tokens` from a
row loaded before the long worker run, so concurrent reruns of
different workers lost each other's tokens/cost.

- One in-process claim per (crew, worker) — the hunt/podcast
  precedent for this single-owner local app — released on every
  exit; a second concurrent rerun of the same worker is refused
  plainly ("already re-running"), which callers already map to
  409. Different workers still rerun in parallel.
- Spend lands as an atomic increment
  (`tokens = coalesce(tokens,0) + delta`, same for cost) at
  write time; concurrent increments compose exactly. Pinned
  end-to-end: 100 + 20 (parallel worker) + 30 (blocked worker)
  = 150 tokens / $1.50, then a post-release rerun = 180.

## 4. Startup/import: measured, flat

3 interleaved fresh-process pairs (`backend.main` import,
TEST_MODE, CPU): base [2.040, 1.906, 1.949] median 1.949 s vs
new [2.226, 2.066, 1.832] median 2.066 s — ranges overlap fully
under parallel-batch load; no saving or regression claimed (the
only backend change is `func` from the already-loaded
sqlalchemy). Import profile at base still shows `backend.models`
self-time as the largest single module; it is eager-required
(chat core) and left alone.

## 5. Evidence

- New `tests/test_p43_perf_mobile_stress.py`: **4 passed** —
  schema lazy + first-load ≤441,500 B gz pinned, core ≡ schema
  for 172 settings via node (incl. generator `--check`,
  validation verdicts, array-default copies), poll guards
  pinned, crew claim + atomic spend end-to-end.
- Neighbours: P12 + P40 + P41 + P42 perf + settings API
  **40 passed** (includes the OpenAPI served-size pin);
  crew mode + extensibility settings **129 passed**. All via
  `run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/p43perf`.
- Frontend: `check_frontend_modules.mjs` **157/157 parse +
  link**; `node --check` clean on touched JS. Ruff: new test
  clean; `crew.py` 3 findings = base count (pre-existing).
- Chromium mobile probe (390×844, touch, API stubbed, static
  serve of base vs new): **63 requests both**, base fetched
  `settings_schema.js`, new fetches `settings_core.js` and not
  the schema, **0 page errors** both, identical first render.
  Real-phone latency/quality is Abhishek's retest after the
  next push/pull — not claimed perfect from this.

## 6. Honest leftovers

- Request-count reduction via `max-age`/SWR still needs a
  coordinator decision (WB-STARTUP stale-module window); lazy
  i18n catalogue still held with the language gate. First-load
  next-largest deferrable slices are chat-core (chat.js,
  message_view, markdown) — not deferrable without splitting
  the heart of the app.
- Crew synthesis is still last-writer-wins across concurrent
  reruns of different workers (each regenerates over its own
  worker snapshot; workers and spend now compose, the prose may
  lag one rerun). The rerun claim is in-process: a multi-process
  deployment could still interleave (same bound as hunt/podcast).
- Poll single-flight trades a little freshness on very slow
  links for bounded requests: a terminal state can be seen up
  to one interval later than an overlapping poll's fastest
  answer. Deliberate on phone data/battery grounds.
