# P23-PERF-STRESS — measured quadratics + atomic-write collisions (Phase 23)

Branch `phase23/perf`, base `cfbe1150`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/tool/table/Alembic/frontend change (first-load untouched).
Shared machine, so CPU times are quoted, not wall times.

## Profiled first (before)

- **Cold start**: re-profiled, no new repeat found — `create_model_field`
  953 calls / 878 distinct definitions, route regexes 2,138 compiles /
  1,918 distinct patterns, `re._compile` otherwise cache hits. Import
  remains breadth-bound ~3.9 s CPU (adapter/path-param caches from
  P10–P22 stand). No cold-start claim made this batch.
- **JS completeness balance quadratic**: `_js_balance_issues` counted
  newlines from the start of the file for every opening bracket.
  2,000 functions (91 KB) 0.33 s CPU; 8,000 (367 KB) **4.51 s CPU**.
  `_js_stub_issues` re-walked braces from every header and re-split
  the whole body: 2,000 nested functions (30 KB) **4.12 s CPU**.
- **Structure robotic-rhythm quadratic**: `detect_structure` ran
  `text.find(para)` + a newline count per paragraph. 8,000
  paragraphs (503 KB) **3.40 s CPU** (2,000: 0.24 s).
- **JS document symbols quadratic**: `_js_symbols` counted newlines
  from the start, `rfind`, and sliced the file tail per symbol.
  8,000 functions (294 KB, inside the 512 KB LSP-lite cap)
  **0.69 s CPU** (2,000: 0.045 s).
- **Checklist duplicate quadratic**: skill validation counted
  duplicates with `list.count` per item — 20,000 items **5.23 s CPU**.
- **Fixed-tmp atomic writes** (P22 leftover): hive, council and
  cassette writes shared one `<name>.tmp`, so two concurrent writers
  to one file could replace each other's half-written tmp. Hive
  registry read-modify-write (create/archive) was unlocked while
  routes build a fresh `Hive` per request — concurrent creates
  silently lost agents (reproduced: 16 threads, fewer than 16 kept).

## Findings fixed (failing-first)

1. **Completeness linear**: running line counter in the balance
   check; one stack pass pairs every `{` with its `}` for the stub
   check (single bracket type, so pairing is exactly the old depth
   walk) and body lines are scanned in place with early exit at the
   first meaningful line. Balance 8,000 functions 4.51 → **0.136 s
   CPU**; deep nesting 4.12 → **0.012 s**; full assessment of the
   367 KB file 4.71 → 0.27 s. Exactness fuzzed against the old
   algorithms: 3,000 random balance inputs, 2,000 random stub
   inputs, byte-identical issue lists.
2. **Structure linear**: paragraph line numbers tracked while
   splitting; an identical repeated paragraph still reports its
   first line (per-line dedupe unchanged, pinned by test). The only
   difference from the old form: a paragraph whose exact text first
   occurs inside an earlier, longer paragraph now reports its own
   line instead of that earlier line. 8,000 paragraphs 3.40 →
   **0.267 s CPU**, all 8,000 findings with exact first/last lines.
3. **JS symbols linear**: line/line-start advance incrementally
   across matches (they arrive in order); tail slice dropped.
   8,000 functions 0.69 → **0.018 s CPU**; 500-case fuzz vs the old
   implementation byte-identical, including no-trailing-newline.
4. **Checklist duplicates counted once** (`Counter`, same duplicate
   set): 20,000 items no longer quadratic (whole skill check well
   under the 2 s test bound; the count alone was 5.23 s).
5. **Unique tmp names + hive registry lock**: hive/council/cassette
   atomic writes use a unique hidden tmp per write and clean it up
   on failure (original kept, no litter); hive create/archive
   read-modify-write is serialised by one process-wide lock
   (16 concurrent creates now keep all 16 agents).

## Evidence

- New `tests/test_p23_perf_stress.py` 9 tests (failing-first:
  6 failed / 2 guards passed pre-fix; the deep-nesting test was
  added failing before its fix).
- Neighbours isolated (`--scratch-dir /dev/shm/s23perf`): new +
  P22/P21 perf + deep-teams + council modes + P8 misc + science
  skill pack + code behaviour + writing/council **158 passed**;
  new + P16 structure + json-store race + batch5/deep/cluster
  skills + P14 perf (first-load budget) **106 passed**.
- Ruff: new test file clean; every touched backend file at its
  base error count (no new findings).

## Honest leftovers

- Cold start remains breadth-bound ~3.9 s CPU; remaining work is
  distinct definitions. Further wins need lazy-route architecture,
  not attempted.
- Hive registry lock is in-process only; two Sangam processes
  sharing one hive directory can still interleave registry writes
  (unique tmp names prevent torn files, last writer wins). The
  `json_store.atomic_update` flock pattern is the known fix if
  multi-process hive use becomes real.
- Spreadsheet varied-2-D-range aggregates (P20/P21 leftover) stand:
  exact float/error order forbids prefix subtraction.
- No browser probe (subagent has no live browser); no frontend
  change in this batch.
