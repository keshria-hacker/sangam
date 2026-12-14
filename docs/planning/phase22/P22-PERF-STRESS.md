# P22-PERF-STRESS — cold start measured + stress/edge (Phase 22)

Branch `phase22/perf`, base `807fb3b5`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/tool/table/Alembic/frontend change (first-load untouched).
Shared machine, so CPU times are quoted, not wall times.

## Profiled first (before)

- **Cold start**: `import backend.main` ~3.9 s CPU median,
  breadth-bound (1,327 routes, 654 pydantic models, 182 tables).
  The P10 adapter cache key included the field `alias`, but
  pydantic drops a standalone field's alias/validation_alias/
  serialization_alias when building the `TypeAdapter` (core-schema
  metadata empty; title/description/examples DO reach it) — 200 of
  849 adapters at full import differed only by alias.
  `get_path_param_names` re-ran its regex 3,883 times for 1,176
  distinct paths.
- **Everyday extract quadratic**: phone suffix-dedupe scanned every
  number seen and collection ran far past the 500 cap. 4,000
  distinct numbers (72 KB, cap 2M chars) cost **1.74 s CPU**;
  20,000 would cost ~43 s.
- **Repetition check quadratic**: `check_no_repetition` used
  `list.count` per distinct sentence/paragraph and normalised
  everything twice — 8,000 distinct sentences (423 KB) ~**1.0 s
  CPU**.
- **Agent file writes truncate-first**: `write_file`/`edit_file`
  overwrote user files in place (disk-full loses the only copy);
  `edit_file` let `OSError` escape instead of the plain `{error}`
  shape. `LocalArtifactStore.save` likewise.
- **Hive corrupt stores crashed**: wrong-shape / non-UTF-8 /
  deeply-nested registry or message JSON raised instead of
  degrading; re-creating an agent whose registry entry was lost
  truncated its existing memory/identity/cursor files.

## Findings fixed (failing-first)

1. **Adapter alias-strip + path-param cache** in
   `field_adapter_cache` (same guarded surface; kill switches
   `SANGAM_ADAPTER_ALIAS_CACHE=0`, `SANGAM_PATH_PARAM_CACHE=0`,
   master `SANGAM_FIELD_CACHE=0`): alias attributes stripped from
   the adapter key only (each field keeps its own `field_info`, so
   alias/default/OpenAPI-title behaviour is unchanged; description
   and default still split the cache, pinned by tests).
   Path-param names cached by path, returned as a fresh set.
   Adapters at import **849 → 649**, 1,176 path entries.
   Interleaved A/B, 7 pairs order alternated: import CPU median
   **3.98 s → 3.91 s** (mean flat under contention, one outlier
   pair; adapter-count reduction is the structural evidence).
   OpenAPI byte-identical on vs off (sha256 prefix `cb6cdbc5349d`,
   2,330 paths).
2. **Extract cap-aware + suffix index**: per-kind collection stops
   at 501 distinct (output + honest `truncated` exact), phone
   suffix-dedupe via a ≥10-digit suffix set. 6,000 numbers:
   quadratic (~3.9 s extrapolated) → **0.004 s CPU**; +91/bare
   dedupe in either order pinned.
3. **Repetition Counter**: normalise once, count once. 8,000
   sentences 1.0 s → **0.065 s CPU**, exact pass/fail pinned.
4. **Atomic agent/artifact writes**: `write_file`, `edit_file` and
   `LocalArtifactStore.save` go through `atomic_write_text/bytes`
   (mode/symlink preserved by the helper); `edit_file` write
   failure returns the plain `{error}` shape and the original file
   stays byte-identical.
5. **Hive degradation**: corrupt registry/message JSON (wrong
   shape, non-UTF-8, deep nesting) degrades/skips instead of
   crashing; `create_agent` never truncates existing
   identity/memory/cursor files.

## Evidence

- New `tests/test_p22_perf_stress.py` 10 tests (failing-first:
  8 failed / 2 guards passed pre-fix).
- Neighbours isolated (`--scratch-dir /dev/shm/s22-perf`): new +
  P21/P20 perf + P10 field-cache + P21 creative + deep-teams +
  phase0 contracts + response-output-eval + workspace-completeness
  **172 passed**.
- Ruff: new test file and `field_adapter_cache.py` clean; other
  touched files at base counts (builtin back to 67 after using the
  absolute-import form).

## Honest leftovers

- Cold start remains breadth-bound ~3.9 s CPU; remaining repeats
  are distinct definitions. Further wins need lazy-route
  architecture, not attempted. The A/B mean was flat under
  contention — only the median and the 200-adapter structural
  reduction are claimed.
- Spreadsheet varied-2-D-range aggregates (P20/P21 leftover) stand:
  exact float/error order forbids prefix subtraction.
- Hive `_atomic_write` still uses a fixed `.tmp` name (two writers
  to one hive file could collide); registry read-modify-write is
  not locked. Recorded, not fixed here.
- No browser probe (subagent has no live browser); no frontend
  change in this batch.
