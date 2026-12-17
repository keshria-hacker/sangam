# P43-OFFICE — SUBTOTAL/AGGREGATE + French depreciation

Branch `p43-office`, base `155e4657` (Phase 42
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched. No UI surface change (the grid already
shows computed values and hides filtered rows; the
new functions simply calculate); DESIGN.md
untouched. RESUME head not edited (coordinator
consolidates); ARCHITECTURE.md unchanged (no
route/table/shape change).

## Audit

P42-OFFICE recorded the last financial leftover:
"AMORDEGRC/AMORLINC (French depreciation) are the
main financial leftovers". Auditing what else still
read `#NAME?` found the bigger everyday hole beside
it: SUBTOTAL and AGGREGATE — the filtered-total pair
an ordinary sheet uses daily — were both missing,
along with ISERR/ERROR.TYPE. This batch builds all
six (KNOWN_FUNCTIONS 391 → 397) in both engines with
identical semantics. Nothing verified in Phase
30–42 was repeated.

## What landed

### 1. SUBTOTAL

Functions 1–11 and 101–111 (AVERAGE/COUNT/COUNTA/
MAX/MIN/PRODUCT/STDEV/STDEVP/SUM/VAR/VARP).
Filter-hidden rows never count, whichever number;
manually hidden rows count for 1–11 and not for
101–111 (verified against LibreOffice with the row
hidden in the file). A cell inside a range argument
whose formula contains a SUBTOTAL or AGGREGATE call
anywhere is skipped as a nested subtotal (verified
for wrapped shapes: `=1+SUBTOTAL(...)`,
`=SUM(SUBTOTAL(...))`, `=IF(TRUE,SUBTOTAL(...),0)`);
a direct single-cell reference to a subtotal still
counts, as does listing subtotal cells as separate
arguments (verified). COUNT ignores an error cell
and COUNTA counts it; the other functions propagate
it. Direct values count as direct SUM arguments do
(TRUE is 1, a date its serial — verified); an array
expression is `#VALUE!` (verified — SUBTOTAL takes
references). Bad function numbers are `#VALUE!`
(Excel; LibreOffice Err:502).

### 2. AGGREGATE

Functions 1–19 with all eight options (ignore
nested subtotals / hidden rows / errors in the
documented combinations). Functions 1–13 take
several refs; 14–19 (LARGE/SMALL/PERCENTILE.INC/
QUARTILE.INC/PERCENTILE.EXC/QUARTILE.EXC) take one
array/ref plus k. Filter-hidden rows follow the
hidden option here, unlike SUBTOTAL. The array form
works, including the ignore-errors pattern
`AGGREGATE(15,6,ROW(A1:A9)/(A1:A9="x"),1)`: inside
AGGREGATE's ignore-errors options the array argument
evaluates tolerantly, error elements riding as
errors to be skipped instead of aborting the whole
expression (both engines). A single error reference
and a bare error expression are skipped too
(verified: both answer 0 for a SUM). Excel wins
where LibreOffice differs: bad function/options
numbers `#VALUE!` (Err:502), MODE with no repeat
`#N/A` and MEDIAN of nothing `#NUM!` (`#VALUE!`),
LARGE/SMALL k outside the data `#NUM!` (`#VALUE!`).

### 3. ROW/COLUMN of a range, error literals

ROW/COLUMN of a multi-cell range now returns its
row/column numbers as an array (modern Excel; the
shape the AGGREGATE pattern above divides by a
condition), spilling in the grid; a single cell
stays scalar. One P32 expectation changed with it:
`=ROW(Prices)` in a column of formulas is now a
blocked spill (`#SPILL!`), not the old
implicit-intersection 1 — recorded in that test.
Error literals (`#VALUE!`, `#N/A`, `#NULL!`,
`#DIV/0!`, `#NAME?`, `#NUM!`, `#REF!`,
`#GETTING_DATA`) parse as error values in both
engines, so ISERR/ERROR.TYPE and IFERROR read them
as Excel writes them; before, every `#...` literal
collapsed to `#REF!` at parse time.

### 4. AMORDEGRC / AMORLINC

The P42-recorded French depreciation pair, closing
the financial family. Period 0 is prorated by
YEARFRAC from purchase to the end of the first
period (all five bases verified, basis 2 included);
basis defaults to 0 and period truncates.
AMORLINC: full annual amount after that, cumulative
capped at cost − salvage, last period taking only
what is left. AMORDEGRC: declining balance at rate
× the French coefficient by life (under 3 years 1,
3–under 5 years 1.5, 5–6 years 2, over 6 years
2.5 — verified at the boundaries), each period
rounded to a whole number, and the final split:
once a declining period would take the book under
salvage, half the book is taken and every later
period is 0, even though the remaining half may sit
under salvage (verified). Domain errors are `#NUM!`
(Excel; LibreOffice Err:502).

### 5. ISERR / ERROR.TYPE

ISERR is TRUE for every error except `#N/A`;
ERROR.TYPE answers Excel's numbers 1–7 and `#N/A`
for a non-error (Sangam's own `#CIRC!`/`#SPILL!`/
`#CALC!` have no Excel number and answer `#N/A`).

### 6. File spelling

AGGREGATE is Excel 2010: `_xlfn.AGGREGATE` in XLSX
and `COM.MICROSOFT.AGGREGATE` in ODS (bare reads
`#NAME?` in LibreOffice from both formats,
verified). SUBTOTAL/AMORDEGRC/AMORLINC/ISERR/
ERROR.TYPE are pre-2007 and ride bare in both.
Existing defined names / LET variables with the new
spellings keep their meaning and win at call time;
authoring new ones is refused as formula words, as
with P36–P42.

## Evidence

- Focused: `tests/test_p43_office.py` (14 tests).
- Neighbours isolated (`/dev/shm/p43off`): P43–P39
  office **66 passed**, P38–P30 office **107
  passed** (after the one recorded P32 ROW
  expectation change), P29–P10 office/sheet **208
  passed**, P32 + stress/perf neighbours **73
  passed**. Total office evidence **381 passed, 0
  failed** (66+107+208, P32 counted once in its
  own run).
- Parity probe (not committed): 122 formulas
  through the Python and JS engines — **0
  differences**, including error codes, hidden-row
  and nested-subtotal shapes.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (the same 122
  formulas, row 3 hidden) → LibreOffice calculates
  every one to the same value from both formats
  except the two recorded deviations below; its
  XLSX↔ODS conversions re-import into Sangam with
  every formula intact and correct (0 differences
  both ways).
- `git diff --check` clean; ruff on the new/changed
  tests clean; ruff on touched Python: 1
  pre-existing error (PLR0917 on `sort_range`,
  present on base, as in P38–P42), none new;
  `node --check` clean on the JS mirror.
- No UI surface changed, so no browser probe was
  run; the browser engine is covered by the JS
  mirror test (22 formulas) and the parity probe.

## Honest leftovers

- Excel wins where LibreOffice deviates (verified):
  the error codes in §2/§4 above, and
  AMORDEGRC's exact-half rounding on basis 4 —
  the probe asset's first period is exactly 327.5,
  Sangam rounds half up to 328 (as LibreOffice
  itself does for every other exact-half case
  probed: 252.5→253, 437.5→438, 281.5→282),
  LibreOffice answers 327 there, apparently from
  its internal arithmetic order. Recorded, not
  chased.
- A saved filter's criteria export to XLSX/ODS but
  the filtered rows are not marked hidden in the
  file (pre-existing export shape), so LibreOffice
  totals a SUBTOTAL over all rows until the filter
  is reapplied there; inside Sangam the filter
  hides the rows and SUBTOTAL totals what shows.
  Marking exported rows hidden would make a
  re-imported sheet keep them manually hidden after
  the filter is cleared, so this stays recorded
  rather than traded.
- Still `#NAME?`, not in this slice: the database
  family (DAVERAGE/DCOUNT/DSUM/…), the engineering
  conversions (BIN2DEC/HEX2DEC/CONVERT/COMPLEX/IM*),
  matrix functions (MMULT/MINVERSE/MDETERM),
  SUMX2MY2/SUMX2PY2/SUMXMY2, RANDARRAY and
  ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE name possible
  next slices. The everyday tail is now thin.

## For the coordinator (RESUME Phase 43 wording)

P43-OFFICE: SUBTOTAL/AGGREGATE land (the
filtered-total pair, both `#NAME?` before) with
hidden/filtered-row and nested-subtotal rules
verified against LibreOffice, AGGREGATE's
ignore-errors array form evaluating tolerantly so
the `ROW(range)/(condition)` pattern works, plus
ROW/COLUMN of a range as an array and error
literals parsing as error values; AMORDEGRC/
AMORLINC close the P42-recorded French depreciation
leftover (coefficient by life, final split
verified); ISERR/ERROR.TYPE complete the slice —
6 functions, both engines, identical semantics
(KNOWN_FUNCTIONS 391 → 397). AGGREGATE rides
`_xlfn.`/COM.MICROSOFT., the rest bare, verified
against LibreOffice 24.2.7.2 both ways; Excel wins
on the recorded error codes and one exact-half
rounding edge. One P32 expectation changed (ROW of
a range spills). Counts stay 729/4/0. Evidence:
381 office tests passed incl. 14 new, 122-formula
Py↔JS parity 0 diffs, LibreOffice round-trips both
directions.
