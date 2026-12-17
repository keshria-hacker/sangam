# P46-OFFICE — the recorded tail: SUMX trio,
# RANDARRAY, ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE

Branch `p46-office`, base `4d7f0444` (Phase 45
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched. No UI surface change (the grid already
shows computed values and spills; the new functions
simply calculate); DESIGN.md untouched. RESUME head
not edited (coordinator consolidates);
ARCHITECTURE.md unchanged (no route/table/shape
change).

## Audit

P45-OFFICE recorded the remaining `#NAME?` tail:
SUMX2MY2/SUMX2PY2/SUMXMY2, RANDARRAY and
ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE. This batch
builds all seven (KNOWN_FUNCTIONS 454 → 461) in
both engines with identical semantics, closing the
recorded tail. A wider audit against the Excel
function list found further honest gaps beyond the
recorded tail (BESSELI/J/K/Y, DELTA, GESTEP,
FREQUENCY, REPLACE, EXPAND, AREAS, CELL/INFO/
ISFORMULA/FORMULATEXT/SHEET/SHEETS, HYPERLINK,
ENCODEURL, BAHTTEXT/PHONETIC/ASC/JIS, and the
service-bound CUBE*/GETPIVOTDATA/RTD/WEBSERVICE/
FILTERXML/IMAGE/TRANSLATE/DETECTLANGUAGE/
STOCKHISTORY/FIELDVALUE/GROUPBY/PIVOTBY/PERCENTOF/
TRIMRANGE group) — recorded under Honest leftovers
as possible next slices, not built here. Nothing
verified in Phase 30–45 was repeated.

## What landed

### 1. SUMX2MY2 / SUMX2PY2 / SUMXMY2

Σ(x²−y²), Σ(x²+y²) and Σ(x−y)² over two same-shape
grids; a shape mismatch is `#VALUE!` (verified).
Element reading verified in LibreOffice: an empty
cell is 0, TRUE is 1 (in a range too), numeric text
counts (`"03"` is 3), plain text is `#VALUE!`
(unlike SUMPRODUCT's 0), and an error cell
propagates its code. A date reads its serial.
Scalars are 1×1 grids, as in Excel/LibreOffice.

### 2. NUMBERVALUE

Locale-independent text-to-number with optional
decimal/group separators. Spaces are ignored even
in the middle, trailing `%` signs each divide by
100 (`"50%%"` is 0.005), a group separator before
the decimal separator is ignored wherever it sits
(`"1,25,50,000"` is 12550000) and after it is
`#VALUE!`, a second decimal separator is
`#VALUE!`, exponent text parses (`"1.5e-2"`), and
a non-text value passes through (TRUE verified in
LibreOffice). An array argument answers element
by element. Excel wins where LibreOffice differs
(verified): empty text is 0 (LibreOffice
`#VALUE!`), only a separator argument's first
character counts (LibreOffice Err:502), and
omitted separators are the English `.` and `,`
(LibreOffice reads its locale — under a POSIX
locale it rejects `"1,000.5"` and `"0.5"` outright
with no separators given). Same separator twice,
an empty or non-text separator, currency symbols
and accounting parentheses are plain `#VALUE!`.

### 3. ARRAYTOTEXT / VALUETOTEXT

Concise format (0, default) renders values as a
General-format cell shows them — numbers at 15
significant digits, dates as serials, TRUE/FALSE,
text unchanged, errors as their code text (never
propagated) — joined `, ` row by row for
ARRAYTOTEXT. Strict format (1) quotes text (inner
quotes doubled) and wraps an array as
`{1,4,"hi";2,5,TRUE}`. Any other format is
`#VALUE!`. A blank VALUETOTEXT is empty text in
both formats; a lone blank ARRAYTOTEXT is
`#VALUE!` while `ARRAYTOTEXT("",1)` is `{""}`
(Excel behaviour; LibreOffice cannot calculate
either function — see §5). VALUETOTEXT of an array
answers element by element with the shape kept.
A blank element inside a multi-cell ARRAYTOTEXT
renders as empty text in both formats — Sangam's
choice, unverified against Excel (LibreOffice
cannot calculate it and Microsoft's article does
not say).

### 4. RANDARRAY

Volatile, honestly, like RAND: a fresh draw on
every recalculation, never a faked fixed value.
`RANDARRAY([rows],[columns],[min],[max],[whole])`
defaults 1×1, 0..1, decimals; omitted arguments
take the defaults, a blank cell reference for
rows/columns is `#CALC!`, rows/columns under 1
are `#CALC!`, min past max is `#VALUE!`, and whole
numbers with a fractional bound are `#VALUE!`
(Excel's documented/observed behaviour;
LibreOffice cannot calculate it — see §5). Equal
bounds are allowed and draw that constant. The
result is a shaped array that spills and composes
(SUM/INDEX/ROWS/COLUMNS) like SEQUENCE, bounded
by the same 10,000-cell cap (`#VALUE!` past it).

### 5. File spelling

SUMX* are pre-2007 and ride bare in XLSX and ODS
(LibreOffice calculates both, verified).
NUMBERVALUE is Excel 2013: `_xlfn.` in XLSX (bare
reads `#NAME?` in LibreOffice, `_xlfn.` calculates,
verified) and bare in ODS, where LibreOffice
calculates it natively (verified; its ODS→XLSX
conversion writes `_xlfn.NUMBERVALUE`).
RANDARRAY rides `_xlfn._xlws.` and
ARRAYTOTEXT/VALUETOTEXT `_xlfn.` in XLSX, preserved
under the same spellings in ODS: LibreOffice
24.2.7.2 reads those three `#NAME?` in every
spelling and format (verified) but preserves their
formulas through XLSX↔ODS conversion, and Sangam
re-imports the converted files calculating every
one correctly (verified, 0 diffs); the ODS export
note names them plainly. Existing defined names /
LET variables with the new spellings keep their
meaning and win at call time; authoring new ones
is refused as formula words, as with P36–P45.

## Evidence

- Focused: `tests/test_p46_office.py` (13 tests).
- Neighbours isolated (`/dev/shm/p46o`, run with
  `~/workspace/sangam/.venv-linux/bin/python` from
  the worktree — the worktree carries no venv):
  P46–P40 office **87 passed**, P39–P30 office
  **122 passed**, P29–P10 office/sheet **208
  passed**. Total office evidence **417 passed, 0
  failed**.
- Parity probe (not committed): 65 formulas
  through the Python and JS engines — **0
  differences**, including error codes, strict
  text character for character and deterministic
  RANDARRAY shapes/bounds.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (the same 9
  formulas) → LibreOffice calculates SUMX* and
  NUMBERVALUE to the same values from both formats
  and reads ARRAYTOTEXT/VALUETOTEXT/RANDARRAY
  `#NAME?` (recorded above); its XLSX→ODS and
  ODS→XLSX conversions re-import into Sangam with
  every formula intact and correct (0 diffs).
- `git diff --check` clean; ruff on the new tests
  clean; ruff on touched Python: 1 pre-existing
  error (PLR0917 on `sort_range`, present on base,
  as in P38–P45), none new; `node --check` clean
  on the JS mirror.
- No UI surface changed, so no browser probe was
  run; the browser engine is covered by the JS
  mirror test (19 formulas) and the parity probe.

## Honest leftovers

- LibreOffice 24.2 cannot calculate RANDARRAY,
  ARRAYTOTEXT or VALUETOTEXT in any spelling or
  format (`#NAME?`, verified); in Excel and Sangam
  they calculate, and LibreOffice preserves their
  formulas through conversion. Their semantics
  follow Excel's documented behaviour, not a
  LibreOffice-verified oracle.
- Excel wins on the NUMBERVALUE deviations in §2
  (empty text 0, separator first character, English
  omitted separators).
- A blank element inside a multi-cell ARRAYTOTEXT
  renders as empty text (Sangam's choice,
  unverified against Excel).
- Still `#NAME?`, not in this slice: BESSELI/J/K/Y,
  DELTA, GESTEP, FREQUENCY, REPLACE, EXPAND, AREAS,
  CELL/INFO/ISFORMULA/FORMULATEXT/SHEET/SHEETS,
  HYPERLINK, ENCODEURL, BAHTTEXT/PHONETIC/ASC/JIS
  name possible next slices; CUBE*/GETPIVOTDATA/
  RTD/WEBSERVICE/FILTERXML/IMAGE/TRANSLATE/
  DETECTLANGUAGE/STOCKHISTORY/FIELDVALUE/GROUPBY/
  PIVOTBY/PERCENTOF/TRIMRANGE are service- or
  pivot-bound and need a product decision, not just
  an engine slice. Array constants (`{1,2;3,4}` in
  a formula) still do not parse — a parser slice of
  its own.

## For the coordinator (RESUME Phase 46 wording)

P46-OFFICE: the tail recorded in P45 lands —
SUMX2MY2/SUMX2PY2/SUMXMY2 (same-shape grids, empty
0, TRUE 1, numeric text counts, plain text
`#VALUE!`), NUMBERVALUE (explicit decimal/group
separators, spaces ignored, trailing % applied,
array elementwise; Excel wins on empty text 0,
separator first character and English omitted
separators), ARRAYTOTEXT/VALUETOTEXT (concise and
strict formats, errors as code text, lone blank
ARRAYTOTEXT `#VALUE!`) and RANDARRAY (volatile
shaped array, `#CALC!` for rows/columns under 1 or
a blank reference, `#VALUE!` for min past max or
fractional whole-number bounds). 7 functions, both
engines, identical semantics (KNOWN_FUNCTIONS
454 → 461). SUMX* ride bare in XLSX and ODS and
NUMBERVALUE `_xlfn.` in XLSX / bare in ODS,
verified against LibreOffice 24.2.7.2 both ways;
RANDARRAY (`_xlfn._xlws.`) and ARRAYTOTEXT/
VALUETOTEXT (`_xlfn.`) are preserved under those
spellings in ODS, read `#NAME?` in LibreOffice
(verified) with the export note naming them, and
survive its conversions re-importing correctly.
Counts stay 729/4/0. Evidence: 417 office tests
passed incl. 13 new, 65-formula Py↔JS parity 0
diffs, LibreOffice round-trips both directions
(9 formulas, re-import 0 diffs).
