# P44-OFFICE — database + matrix functions

Branch `p44-office`, base `55209769` (Phase 43
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched. No UI surface change (the grid already
shows computed values and spills array results; the
new functions simply calculate); DESIGN.md
untouched. RESUME head not edited (coordinator
consolidates); ARCHITECTURE.md unchanged (no
route/table/shape change).

## Audit

P43-OFFICE recorded the remaining `#NAME?` tail:
the database family (DAVERAGE/DCOUNT/DSUM/…), the
engineering conversions (BIN2DEC/HEX2DEC/CONVERT/
COMPLEX/IM*), matrix functions (MMULT/MINVERSE/
MDETERM), SUMX2MY2/SUMX2PY2/SUMXMY2, RANDARRAY and
ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE. This batch
builds the two coherent families an ordinary sheet
is most likely to carry from another program — the
full database family and the matrix family, 16
functions (KNOWN_FUNCTIONS 397 → 413) in both
engines with identical semantics. Nothing verified
in Phase 30–43 was repeated.

## What landed

### 1. Database family

DAVERAGE, DCOUNT, DCOUNTA, DGET, DMAX, DMIN,
DPRODUCT, DSTDEV, DSTDEVP, DSUM, DVAR, DVARP over
(database, field, criteria). Field is a column
number (truncating, TRUE reads as column 1) or a
header label in any case; an omitted field counts
matching records for DCOUNT/DCOUNTA (verified). A
bad label or column is `#VALUE!` (Excel;
LibreOffice Err:504). Criteria columns name
database columns by label; rows are OR, columns
AND, a blank criteria cell restricts nothing and a
header-only criteria range matches every record
(all verified). Criteria matching reuses the
COUNTIF-style matcher, so comparisons and
wildcards read the same everywhere. Computed
criteria work the Excel way: a blank or unmatched
header whose formula cells answer TRUE/FALSE per
record, relative rows shifting from the first data
row (LibreOffice answers Err:504 there — Excel
wins); a constant under an unmatched header is
`#VALUE!`. An error in a column nobody reads never
poisons the answer (verified: DSUM ignores an
error yield in an excluded record); a matching
record's field error propagates, even for
DCOUNT/DCOUNTA (verified). Empty results: DSUM/
DMAX/DMIN/DPRODUCT 0, DAVERAGE `#DIV/0!` (verified);
spread of too few values `#DIV/0!` (Excel;
LibreOffice `#NUM!`). DGET answers the single
match's field, `#VALUE!` for none (verified) and
`#NUM!` for several (Excel; LibreOffice Err:502).

### 2. Matrix family

MMULT, MINVERSE, MDETERM, MUNIT. Results spill
like the other array families. Inverse and
determinant share one Gauss-Jordan pass with
partial pivoting, step-for-step identical in both
engines; a pivot vanishing against the matrix
scale is singular — MDETERM answers 0 there
(verified), MINVERSE `#NUM!` (Excel; LibreOffice
Err:502). Non-square and dimension-mismatched
shapes are `#VALUE!`. Text (numeric text too) and
blanks inside a matrix are `#VALUE!` (verified);
TRUE reads as 1 and a date as its serial
(verified); an error cell propagates its own code.
MUNIT truncates its size and `MUNIT(0)` is
`#VALUE!` (Excel; LibreOffice Err:502).

### 3. File spelling

MUNIT is Excel 2013: `_xlfn.MUNIT` in XLSX (bare
reads `#NAME?` in LibreOffice, verified) and bare
in ODS (verified — LibreOffice writes it bare
there too, and `_xlfn.` when converting back to
XLSX). The other fifteen are pre-2007 and ride
bare in both formats. Existing defined names / LET
variables with the new spellings keep their
meaning and win at call time; authoring new ones
is refused as formula words, as with P36–P43.

## Evidence

- Focused: `tests/test_p44_office.py` (11 tests).
- Neighbours isolated (`/dev/shm/p44off`, run with
  `~/workspace/sangam/.venv-linux/bin/python` from
  the worktree — the worktree carries no venv):
  P44–P40 office **62 passed**, P39–P30 office
  **122 passed**, P29–P10 office/sheet **208
  passed**. Total office evidence **392 passed, 0
  failed**.
- Parity probe (not committed): 65 formulas
  through the Python and JS engines — **0
  differences**, including error codes, computed
  criteria and spill shapes.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (the same 65
  formulas) → LibreOffice calculates every one to
  the same value from both formats except the
  recorded deviations below; its XLSX→ODS and
  ODS→XLSX conversions re-import into Sangam with
  every formula intact and correct (MUNIT bare in
  ODS, `_xlfn.` in XLSX, as Sangam writes them).
- `git diff --check` clean; ruff on the new tests
  clean; ruff on touched Python: 1 pre-existing
  error (PLR0917 on `sort_range`, present on base,
  as in P38–P43), none new; `node --check` clean
  on the JS mirror.
- No UI surface changed, so no browser probe was
  run; the browser engine is covered by the JS
  mirror test (21 formulas) and the parity probe.

## Honest leftovers

- Excel wins where LibreOffice deviates (verified):
  the error codes in §1–§2 above; computed
  criteria (LibreOffice Err:504, Excel evaluates);
  database-criteria wildcards read from ODS
  (LibreOffice answers 0 for `App*` there, matches
  from XLSX; Excel matches from both); DGET of a
  matching error cell propagates that error
  (LibreOffice answers `#VALUE!`).
- Still `#NAME?`, not in this slice: the
  engineering conversions (BIN2DEC/HEX2DEC/
  CONVERT/COMPLEX/IM*), SUMX2MY2/SUMX2PY2/SUMXMY2,
  RANDARRAY and ARRAYTOTEXT/VALUETOTEXT/
  NUMBERVALUE name possible next slices. The
  everyday tail is now thin.

## For the coordinator (RESUME Phase 44 wording)

P44-OFFICE: the database family (DAVERAGE/DCOUNT/
DCOUNTA/DGET/DMAX/DMIN/DPRODUCT/DSTDEV/DSTDEVP/
DSUM/DVAR/DVARP) and the matrix family (MMULT/
MINVERSE/MDETERM/MUNIT) land — both recorded
`#NAME?` in P43 — with label/number/omitted field
forms, OR/AND criteria, blank-cell and header-only
rules and error-cell behaviour verified against
LibreOffice, computed criteria evaluated per record
the Excel way (LibreOffice Err:504), and matrix
results spilling; 16 functions, both engines,
identical semantics (KNOWN_FUNCTIONS 397 → 413).
MUNIT rides `_xlfn.` in XLSX and bare in ODS, the
rest bare, verified against LibreOffice 24.2.7.2
both ways; Excel wins on the recorded error codes,
computed criteria and ODS wildcards. Counts stay
729/4/0. Evidence: 392 office tests passed incl.
11 new, 65-formula Py↔JS parity 0 diffs,
LibreOffice round-trips both directions.
