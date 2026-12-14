# P20-PERF-STRESS — cold start measured + stress/edge (Phase 20)

Branch `phase20/perf`, base `2acee703`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/table/Alembic change. Shared machine, so CPU times are
quoted, not wall times.

## Profiled first (seeded, before)

- **Cold start**: `import backend.main` 4.18–4.78 s CPU (median
  ~4.26 s), RSS ~149 MB, breadth-bound as recorded in P19 (backend
  self-time dominates; route registration ~46% in P10's profile).
  Inside registration, FastAPI re-analysed every shared dependency
  per route: `get_dependant` was called 1,998 repeat times for 269
  distinct (callable, name, scopes, use_cache, scope, path-param
  names) definitions — the auth dependency alone once per
  authenticated route. `analyze_param` caching was also measured
  (smaller win, shared `ModelField` risk); dependant caching won.
  httpx/rich/yaml eager imports re-checked: yaml is ~27 ms CPU,
  httpx ~100 ms but with 32 importers and patch points — neither
  landed; no architecture risk taken for ~1–2%.
- **Spreadsheet range aggregates quadratic**: 1,000 cells each
  `=SUM(A1:A5000)` took **15.2 s CPU**; every aggregate re-walked
  every cell in its range, so total work is formula-cells ×
  range-size, unbounded inside the sheet caps (20k cells/sheet,
  10k range cells). A running-total column `=SUM(A1:A{r})` is the
  same quadratic in realistic dress (5,000 rows = 12.5M cell
  visits). The browser mirror (`spreadsheet_core.js`) had the
  identical shape, and the grid re-evaluates on edit — a freeze,
  not just export lag. Diagram import, data analysis, workflow
  validation and RAG chunking were probed at scale and are capped /
  linear (mermaid 32k nodes 0.86 s CPU then honest cap refusal;
  CSV row cap; workflow node cap).
- **Remaining in-place overwrites (P19 leftover)**: instincts,
  image-overlay doc/session, browser-replay recording, skill
  audit + manifest, skill verify lock + packs lock, package lock,
  versioned `SKILL.md`, plus new-file learnings/notes writes —
  all truncate-then-write.
- **Wrong-shape instincts store**: a list of non-dicts / missing
  `pattern` / string `tags` / string `confidence`, or deeply
  nested JSON, crashed `get_relevant_instincts` (the code-agent
  prompt path) instead of degrading like a corrupt file.
  Overlay doc/session reads had the same deep-nesting hole.

## Findings fixed (failing-first)

1. **Range aggregates bounded by construction** (Python + JS
   mirror, exact semantics): evaluator-scoped caches for range
   results (successes only), single-range aggregates
   (SUM/AVERAGE/MIN/MAX/COUNT/COUNTA/AND/OR/CONCAT), and
   single-column/single-row **prefix aggregates** built lazily,
   extended only as far as queried, in plain-walk order — so
   float summation order, first-error propagation and circular
   semantics are identical (prefix[k] is the left-to-right partial
   result, never a subtraction; a recorded line error re-raises
   only for queries covering it). After: 1,000×`SUM(A1:A5000)`
   15.2 s → **0.07 s CPU**; running-total 5,000 rows → 0.16 s;
   1,000× 2-D `SUM(A1:B5000)` → 0.12 s.
2. **Shared-dependency analysis cached** in
   `field_adapter_cache` (same guarded surface + kill switch as
   P10): sub-dependants keyed by (callable, name, own/parent
   scopes, use_cache, scope, full path-param name set — full set,
   because nested dependencies classify against the same path).
   Hits return a shallow copy with `path` corrected (override
   rebuilding reads it); the top-level endpoint dependant is never
   cached (parameterless insertion mutates it). Interleaved A/B:
   import CPU median 4.26 s → 4.11 s (cached lower in every pair),
   RSS unchanged, OpenAPI byte-identical (sha256 prefix
   `8cc34f2d`, 2,330 paths both ways). Cache state at full import:
   848 adapters / 1,350 signatures / 269 dependants.
3. **Atomic overwrites wired** via the P18 `atomic_write_text`
   helper: instincts, image overlays (doc + session), browser
   replay, skill audit/manifest, verify lock/packs lock, package
   lock, versioned `SKILL.md`, learnings + memory-note creation.
4. **Corrupt-shape degradation**: instincts entries sanitised on
   read (non-dict/no-pattern dropped, tags/confidence coerced to
   reader-assumed shapes, extra keys kept); deep-nesting
   `RecursionError` caught in instincts + overlay reads.

## Evidence

- New `tests/test_p20_perf_stress.py` 14 tests (failing-first:
  repeated-SUM 5.40 s CPU pre-fix vs 2.5 s bound; running-total,
  JS-mirror timing, dependant-cache stats, atomicity under
  simulated fsync disk-full, instincts bad-shape — all failed or
  were absent pre-fix; exact-semantics tests pin float order,
  error/cycle, row/cross-sheet ranges, path-vs-query nested
  dependency classification, and dependency-override path).
- Neighbours isolated (`--scratch-dir /dev/shm/s20perf`): P20 +
  p10-sheet + p10-field-cache + p19-perf + learnings + overlays +
  replay + versioning **118 passed**; office p11/p12/p13 +
  autoskills + auth **152 passed**.
- Ruff: new test file and new code clean; touched files carry only
  pre-existing backlog findings.

## Honest leftovers

- Cold start remains breadth-bound ~4.1 s CPU; httpx/rich (via
  providers) and yaml eager imports stand, measured and declined
  above. No lazy-route architecture attempted.
- Spreadsheet aggregates over *varied* 2-D ranges (not identical,
  not single-line) still walk their range per formula; identical
  repeats and all single-line shapes are O(1)/prefix. Multi-arg
  aggregates walk each argument (range lists themselves cached).
- Versioned skill save records archive + changelog before the
  atomic `SKILL.md` replace (pre-existing ordering): a failed
  replace leaves a changelog entry for a save that did not land;
  the prior `SKILL.md` is intact and a retry records a new entry.
- Remaining plain writes are append-only logs, CLI report outputs,
  hive seed files, and user-directed file-tool writes — deliberate.
- No browser probe (subagent has no live browser); the JS change
  is covered by the node subprocess test in the new suite.
