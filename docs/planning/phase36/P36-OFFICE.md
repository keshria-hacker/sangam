# P36-OFFICE — the everyday formula family evaluates

Branch `p36-office`, base `684d0db5` (Phase 35 COMPLETE),
code commit `70350914`.
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and the
language hold untouched. No UI change (the grid already
shows computed values; the new functions simply calculate);
Phase 23 UI laws and DESIGN.md untouched.

## Audit

Phases 30–35 built the daily-driver, financial, array,
LET/LAMBDA and helper families, but the functions an
ordinary sheet uses most — `PRODUCT`, `STDEV`, `ROUNDUP`,
`CEILING`, `WORKDAY`, `NETWORKDAYS`, `XMATCH` — still read
`#NAME?` in both engines. A probe of 51 everyday formulas
confirmed every one missing. That is the highest-value
office gap left: any real Excel/LibreOffice file opened in
Sangam hits it immediately, no AI needed. All 70 functions
landed in both engines with identical semantics.

## What landed

### 1. Seventy functions, both engines, one semantics

- Math: `PRODUCT`, `SUMSQ`, `ROUNDUP`, `ROUNDDOWN`,
  `TRUNC`, `SIGN`, `CEILING`, `FLOOR`, `MROUND`,
  `QUOTIENT`, `EVEN`, `ODD`, `EXP`, `LN`, `LOG`, `LOG10`,
  `PI`, `SIN`/`COS`/`TAN`/`ASIN`/`ACOS`/`ATAN`/`ATAN2`
  (Excel's `ATAN2(x, y)` order), `DEGREES`, `RADIANS`,
  `GCD`, `LCM`, `FACT`, `COMBIN`, `PERMUT`.
- Statistics: `STDEV`/`VAR` (sample), `STDEVP`/`VARP`
  (population), `PERCENTILE`, `QUARTILE`, `RANK`, `MODE`,
  `GEOMEAN`, `HARMEAN`. Aggregates read cells exactly as
  `SUM`/`MEDIAN` do (numeric text counts, words/booleans/
  dates do not).
- Logic/info/text: `XOR`, `ISEVEN`, `ISODD`, `ISLOGICAL`,
  `ISNONTEXT`, `TYPE` (1/2/4/16/64, errors caught as 16),
  `N` (a date reads as its Excel serial), `T`, `CHAR`,
  `CODE`, `CLEAN`, `TEXTBEFORE`, `TEXTAFTER` (instance
  from either end, case-fold, match-end, if-not-found).
- Dates/clock: `HOUR`, `MINUTE`, `SECOND`, `TIMEVALUE`
  (`13:30`, `1:30 PM`), `DATEDIF` (Y/M/D/YM/YD/MD),
  `DAYS`, `NETWORKDAYS` and `WORKDAY` (holidays, reversed
  ranges answer negative), `WEEKNUM` (return types
  1/2/11–17/21), `ISOWEEKNUM`.
- Lookup/shape: `XMATCH` (exact/wildcard/next-smaller/
  next-larger, search from either end), `LOOKUP` (vector
  and array forms), `CHOOSECOLS`, `CHOOSEROWS`,
  `WRAPROWS`, `WRAPCOLS` — the shapers spill into empty
  cells like the P31 array family, pad cell `#N/A` unless
  the caller names a pad.
- Honest errors throughout: mixed-sign `CEILING`/`FLOOR`/
  `MROUND` is `#NUM!`, `MODE` with no repeat is `#N/A`,
  `FACT(171)` and `EXP(1000)` are `#VALUE!` (bounded,
  never a hang), bad arity is `#VALUE!`.

### 2. File spelling, verified against LibreOffice

- XLSX: `XOR`, `ISOWEEKNUM`, `DAYS`, `XMATCH`,
  `TEXTBEFORE`, `TEXTAFTER`, `CHOOSECOLS`, `CHOOSEROWS`,
  `WRAPROWS`, `WRAPCOLS` ride Excel's `_xlfn.` prefix.
  Verified: written bare they read `#NAME?` in
  LibreOffice 24.2.7.2; with `_xlfn.` the first three
  calculate there and the rest are preserved for
  Excel/Sangam.
- ODS: `CEILING`/`FLOOR` ride `COM.MICROSOFT.*` —
  LibreOffice's own spelling for Excel's legacy pair
  (the bare ODF functions differ on negatives);
  `XOR`/`ISOWEEKNUM`/`DAYS` stay bare (LibreOffice
  calculates them); `XMATCH`/`TEXTBEFORE`/`TEXTAFTER`/
  `CHOOSE*`/`WRAP*` ride `_xlfn.` and are named in the
  ODS export note as `#NAME?` in LibreOffice, export as
  Excel there — never a silent drop.
- Where Excel and LibreOffice differ, Excel wins and it
  is recorded: `MODE` no-repeat `#N/A` (LibreOffice
  `#VALUE!`), `TYPE(TRUE)` 4 (LibreOffice 1), `DATEDIF`
  `"MD"` never negative (LibreOffice answers −1 for
  31 Jan → 1 Mar; Sangam answers 1, days past the
  whole-month anchor).

### 3. Existing names keep their meaning

A workbook already carrying a defined name with one of
these spellings — `Fact` the recursive LAMBDA is the P34
shape — keeps calling that name (and a LET variable
shadows the same way); name cleaning no longer drops it.
Authoring a *new* name with a function spelling is still
refused in plain words, as before. This was caught by the
P34 neighbour test failing, not by inspection.

## Evidence

- Focused: `tests/test_p36_office.py` (20 tests) +
  P35/P34/P33/P32 office — **63 passed** isolated
  (`/dev/shm/p36office`).
- Neighbours: P31–P11 office + P10 sheet — **225 passed**
  isolated. Total office evidence 288 passed, 0 failed.
- Parity probe (not committed): 157 formulas through the
  Python and JS engines — **0 differences**, including
  error codes and dates.
- LibreOffice **24.2.7.2** real round-trip, both ways:
  Sangam XLSX and ODS (14 formulas: PRODUCT, STDEV,
  CEILING/FLOOR negatives, XOR, ISOWEEKNUM, DAYS, XMATCH,
  TEXTBEFORE, CHOOSECOLS, WRAPROWS, WORKDAY,
  NETWORKDAYS, DATEDIF) → LibreOffice calculates all
  except XMATCH/TEXTBEFORE/CHOOSECOLS/WRAPROWS (`#NAME?`,
  named in the ODS note) → its ODS/XLSX conversions
  re-import into Sangam with every formula intact and
  every value correct, `_xlfn.` spellings preserved.
- Browser probe (Playwright Chromium, real
  `spreadsheet_core.js` module, 1280px and 390px):
  **22/22 checks** — PRODUCT/STDEV/WORKDAY/XMATCH/
  TEXTBEFORE calculate, WRAPROWS spills 1/2/3/4, no
  sideways scroll at phone width, no page errors.
- `git diff --check` clean; ruff on touched Python: 1
  pre-existing error (PLR0917 on `sort_range`, present on
  base), none new; new test file ruff-clean.

## Honest leftovers

- LibreOffice cannot calculate XMATCH/TEXTBEFORE/
  TEXTAFTER/CHOOSECOLS/CHOOSEROWS/WRAPROWS/WRAPCOLS yet
  (verified); Excel can, Sangam can, and the ODS export
  note names them. The `_xlfn.` spelling was not verified
  against real Excel here — only LibreOffice preservation
  and Sangam's own reader, as with `_xlpm.` in P35.
- Still `#NAME?`, deliberately not in this slice:
  dotted modern spellings (`STDEV.S`, `PERCENTILE.INC`,
  `RANK.EQ`, `CEILING.MATH`), `YEARFRAC`, `NETWORKDAYS.INTL`/
  `WORKDAY.INTL`, `TEXTSPLIT`, `REGEX*`, financial
  leftovers (`XIRR` exists; `MIRR`/`EFFECT` do not),
  `RAND`/`RANDBETWEEN` (volatile — needs a recalculation
  story first), and the A-variants (`AVERAGEA`, `STDEVA`)
  whose text/boolean counting differs from Sangam's
  aggregate reading.
- `CHAR` follows Excel's 1–255 range; a Unicode code
  point above 255 refuses `#VALUE!` rather than guessing.
- DATEDIF `"MD"` follows the whole-month anchor, not
  Excel's known-buggy MD; the difference shows only on
  month-end starts.

## For the coordinator (RESUME Phase 36 wording)

P36-OFFICE: the everyday formula family evaluates in both
engines — 70 functions (rounding variants, PRODUCT/SUMSQ,
STDEV/VAR/PERCENTILE/QUARTILE/RANK/MODE, trig/log/GCD/
LCM/FACT/COMBIN, XOR/TYPE/N/T, CHAR/CODE/CLEAN, clock
parts, DATEDIF/NETWORKDAYS/WORKDAY/WEEKNUM, XMATCH/
LOOKUP, TEXTBEFORE/TEXTAFTER, CHOOSE/WRAP with spill);
Excel `_xlfn.` spelling for the newer names and ODS
`COM.MICROSOFT.CEILING/FLOOR`, both verified against
LibreOffice; existing Fact-style defined names keep their
meaning. Counts stay 729/4/0. Evidence: 288 office tests
passed incl. 20 new, 157-formula Py↔JS parity 0 diffs,
LibreOffice 24.2.7.2 round-trip both directions, Chromium
probe 22/22 at 1280/390px.
