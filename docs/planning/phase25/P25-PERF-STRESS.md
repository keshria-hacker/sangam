# P25-PERF-STRESS — P24 sheet-rule quadratics, scrub quadratic, user-regex leftovers (Phase 25)

Branch `phase25/perf`, base `728c9ff1` (Phase 24 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic/
frontend change (first-load untouched). Shared machine, so CPU
times are quoted, not wall times, except bounded-regex budgets.
The hunt concentrated on code Phase 24 itself added (sheet
layout/rules, secret scrubbing) plus the remaining unbounded
user-regex sites.

## Profiled first (before)

- **Cold start**: `import backend.main` ~4.9–5.2 s CPU (3 runs).
  cProfile: `backend.api` dominates; 1,346 FastAPI route
  registrations and pydantic model construction are the breadth,
  no single module is a safe lever. Lazy-route architecture
  remains the only real step and was not attempted (destabilising
  risk, per batch rules); no cold-start claim this batch.
- **Duplicate/unique conditional formatting** (P24-OFFICE): every
  cell in the rule range rescanned the whole range.
  20×20/40×40/50×50 cells: 0.136/2.485/6.329 s CPU; a rule at the
  10,000-cell range cap extrapolates to ~100 s, on every grid
  render and PDF export.
- **Merge lookup** (P24-OFFICE): `merge_at` re-parsed every merge
  range per query; fill and PDF export ask per cell.
  10,000/50,000 queries against 200 merges: 5.05/25.74 s CPU; a
  250,000-cell export extrapolates past two minutes. The PDF path
  also rescanned all rows/columns per merged cell for span
  geometry.
- **Print-area cleaning**: list-membership dedupe with no early
  exit, though only 8 areas are kept. 20,000 distinct valid
  areas: 2.66 s CPU on workbook normalise.
- **Validation list options** (P24-OFFICE): choices read by
  scanning the named rectangle cell by cell; an empty
  5,000×200 source range cost 0.60 s CPU per check.
- **Workflow secret scrub** (P24-AUTO): template refs are
  protected as `\x00N\x00` placeholders, then restored with one
  full-text `replace` per template. 2,000/5,000/10,000 refs:
  0.045/0.523/2.131 s CPU — quadratic in a shared/exported
  workflow definition.
- **Eval regex scorer + output-validation pattern**: the last
  unbounded user-authored regexes. `(a|aa)+$` at 20/24/26 chars:
  ~0.004/0.03/0.09 s CPU and doubling every ~2 chars, run against
  model reply text (eval) and instance strings (schema pattern,
  which also had no length cap and could repeat per subschema).

## Findings fixed (failing-first)

1. **Duplicate counts once per rule**: `_duplicate_counts` counts
   casefolded text over the range in one pass; per-cell match is
   a dict lookup. 50×50: 6.329 → **0.009 s CPU**; 100×100
   (10,000 cells, the range cap): **0.033 s**. Decisions identical
   (randomised brute-force equivalence for both kinds, incl.
   bool/number/date-shaped text folding).
2. **Merge map for hot paths**: `merge_map(sheet, bounds)` builds
   the clipped (row, col) → area dict once (first merge wins,
   exactly `merge_at`); fill and PDF export use it, and the PDF
   path precomputes span geometry per merge instead of rescanning
   rows/columns per cell. `_range_bounds` is `lru_cache`d, so
   `merge_at` itself drops 25.74 → **1.03 s** per 50,000 queries;
   building the map for a 250,000-cell grid: **0.002 s CPU**.
   Equivalence pinned cell-by-cell incl. overlapping merges.
3. **Print areas early exit**: stop once 8 distinct areas are
   kept (later items cannot change the result — exact), set
   membership. 20,000 distinct: 2.66 → **0.0001 s CPU**.
4. **List options from filled cells**: walk `sheet["cells"]`
   (≤20,000 after normalising), filter to the rectangle, sort
   row-major, cap 100 — same options, same order. Empty
   5,000×200 range: 0.60 → **<0.001 s CPU**.
5. **Scrub restore single pass**: one `re.sub` over placeholders.
   10,000 refs: 2.131 → **0.026 s CPU**; output byte-identical on
   the measured cases, secrets beside templates still scrubbed
   (pinned). One deliberate edge change: a template whose own
   text contains a `\x00N\x00` placeholder is restored verbatim
   instead of being expanded by a later replace — the old
   behaviour corrupted such templates.
6. **Eval + output-validation regex bounded**: both run through
   `user_regex_search_many` (2 s budget, `regex` engine timeout
   or abandoned daemon thread). A catastrophic pattern is now a
   failed check / named validation error ("pattern took too long
   to run"), never a hang, never a silent pass. Output validation
   shares one deadline across every pattern in the schema
   (`timeout_seconds` added to `user_regex_search_many`; five
   hostile `anyOf` patterns took the same ~one budget as one),
   and schema patterns over the shared 1,000-char bound are a
   plain schema error. Ordinary patterns keep exact
   `re.search` semantics (pinned).

## Evidence

- New `tests/test_p25_perf_stress.py` 8 tests (failing-first:
  the quadratic cases measured on base above; the catastrophic
  regex cases hang on base and were measured at small sizes).
- Neighbours isolated (`--scratch-dir /dev/shm/p25-perf`): new +
  P24/P23 perf + P24 office + output validation + P8 eval +
  P24 auto-agent + performance cluster: **112 passed**.
  P13/P23 office + export/import cluster + P11 auto-agent +
  P22 perf: **72 passed**.
- Ruff: new test file clean; every touched backend file at or
  below its base error count.

## Honest leftovers

- Cold start remains breadth-bound (~5 s CPU here, route
  registration + model construction); lazy-route architecture
  not attempted.
- Bounded-regex fallback (no `regex` engine installed) abandons
  a daemon thread that keeps burning CPU — the pre-existing
  honest cost, now shared by eval/output validation.
- A schema pattern the `regex` engine rejects but `re` accepts
  now fails validation with the reason named, instead of the
  old silent pass; instance strings over the shared 2M-char
  text bound likewise error by name.
- Eval runs can still spend one 2 s budget per regex scorer
  (12 per case); only output validation shares a deadline.
- No browser probe (subagent has no live browser); no frontend
  change in this batch.
