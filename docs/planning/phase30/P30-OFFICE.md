# P30-OFFICE — daily-driver formula parity (2026-12-15)

Branch `p30-office`, base `7ae922bd` (Phase 29 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency, no UI
or CSS change (the grid already shows computed values; the JS
engine is lazy, so first-load is unchanged).

## What probing found

The formula engine knew ~40 functions. An ordinary Excel or
LibreOffice sheet using `COUNTIF`/`SUMIF`, `VLOOKUP`/`INDEX`/
`MATCH`/`XLOOKUP`, `MEDIAN`, `TEXTJOIN` and friends imported with
every such cell showing `#NAME?`, and highlight/checking rules
using them were refused as unknown functions. Adjacent defects:
`ROUND` used banker's rounding (2.5 → 2; Excel/LibreOffice give
3, and 2.675 → 2.67 instead of 2.68), `SEARCH` had no wildcards
(the P27 leftover), `DATE`/`TIME` refused overflow instead of
rolling (`DATE(2024,13,1)`, `TIME(25,70,0)`), `SQRT(-1)` said
`#VALUE!` instead of `#NUM!`, newer functions were written to
XLSX without Excel's `_xlfn.` prefix (Excel repairs or `#NAME?`s
such files — this included the already-shipped `CONCAT`), and
Excel/ODS spellings (`_xlfn.XLOOKUP`, `COM.MICROSOFT.TEXTJOIN`,
`TRUE()`/`FALSE()`) read back as `#NAME?`.

## What landed (both engines, Python + JS mirror)

- **Criteria family**: `COUNTIF`, `COUNTIFS`, `SUMIF`, `SUMIFS`,
  `AVERAGEIF`, `AVERAGEIFS`, `MAXIFS`, `MINIFS` — comparison
  criteria (`">15"`, `"<>apple"`), text wildcards, date criteria,
  empty/non-empty (`""`/`"<>"`), `SUMIF`'s sum range read at the
  criteria size from its corner, mismatched ranges an honest
  `#VALUE!`, average-of-nothing `#DIV/0!`, max-of-nothing 0.
- **Lookup family**: `VLOOKUP`, `HLOOKUP`, `INDEX` (including
  whole-row/column `0` forms usable inside `SUM`), `MATCH`
  (exact with wildcards, ascending/descending approximate),
  `XLOOKUP` (if-not-found, exact/next-smaller/next-larger/
  wildcard match modes, search from last), `IFNA` (catches only
  `#N/A`) and `ISNA`. Not-found is `#N/A`, as in Excel.
- **Stats/text/date**: `MEDIAN`, `LARGE`, `SMALL`, `COUNTBLANK`,
  `SUMPRODUCT`, `TEXTJOIN`, `SUBSTITUTE`, `REPT` (bounded),
  `EXACT`, `PROPER`, `VALUE` (number/percent/date/time text),
  `EDATE`, `EOMONTH`, `WEEKDAY`, `DATEVALUE`.
- **Semantics fixes**: `ROUND` halves away from zero through the
  decimal spelling; `SEARCH` wildcards (`*`, `?`, `~` escape);
  `DATE`/`TIME` overflow rolls like Excel; `SQRT` of a negative
  is `#NUM!`; `TRUE()`/`FALSE()` parse as booleans.
- **File spellings**: XLSX export prefixes post-2007 functions
  (`XLOOKUP`, `TEXTJOIN`, `CONCAT`, `MAXIFS`, `MINIFS`, `IFNA`)
  with `_xlfn.`; the parser strips `_xlfn.`/`_xlfn._xlws.`/
  `COM.MICROSOFT.` so Excel- and LibreOffice-written files
  evaluate. ODS export writes `COM.MICROSOFT.TEXTJOIN`/`CONCAT`
  (LibreOffice's spelling, verified by conversion) and the ODS
  export note names `XLOOKUP`/`MAXIFS`/`MINIFS`, which
  LibreOffice 24.2 cannot calculate from ODS (`#NAME?` there;
  the formula is written and Sangam/Excel read it).
- Highlight/checking rule authoring now accepts the new
  functions (known-functions list in both engines); the P27–P29
  pins that used `VLOOKUP` as the unknown-function example now
  use `OFFSET`, and the P28 pin that asserted `TIME(25,0,0)` is
  an error now asserts Excel's 01:00.

## Evidence

- New `tests/test_p30_office.py`: 8 tests, all failing-first,
  all passed (criteria, lookups, stats/text/date, ROUND/SEARCH/
  DATE/TIME, rule authoring, XLSX spelling both ways, ODS
  spelling + note, JS-mirror parity over the same formulas).
- Neighbours via the isolated runner: P30+P29+…+P19+P15+P14+
  P13+P12+P11 office + P10 sheet — **216 passed** (first run
  215 passed with the P28 `TIME` pin failing, updated to the
  intended behaviour and re-run green). `test_document.py`
  (the `odf_formula_to_excel` prefix strip) 129 passed
  standalone; a combined run's 24 document failures were a
  `/dev/shm` scratch ENOSPC artifact, proven by the standalone
  green run. Frontend modules 155/155 parse + link;
  design-slop 0 FAIL / 1 deliberate WARN; ruff clean on the new
  test, `spreadsheet.py` at its 1 pre-existing error;
  `git diff --check` clean.
- LibreOffice 24.2.7.2 headless, real conversions both ways:
  ground-truth recalculation of 47 probe formulas set the
  expected values; a Sangam-authored workbook (COUNTIF, SUMIFS,
  VLOOKUP, INDEX, MATCH, MEDIAN, TEXTJOIN, CONCAT, ROUND,
  SEARCH, EOMONTH, MAXIFS, XLOOKUP, IFNA) exported to XLSX and
  recalculated by LibreOffice matches Sangam on every cell
  except XLOOKUP (`#NAME?` — LibreOffice 24.2 has no XLOOKUP;
  the `_xlfn.` spelling is Excel's). The same workbook as ODS
  matches except XLOOKUP/MAXIFS (`#NAME?`, named in the export
  note) and wildcard `MATCH`/`SEARCH` (LibreOffice's ODS
  wildcard setting, not a spelling difference). LibreOffice-
  written ODS imports back into Sangam with the same values.
- Browser probe (headless Chromium, desktop 1280 + phone 390):
  18/18 — the real `spreadsheet_core.js` module evaluated in
  the page gives the same values, 0 page errors. (Grid UI is
  unchanged; this probes the engine the grid runs.)

## Honest leftovers

- Still unknown functions include volatile/reference ones
  (`OFFSET`, `INDIRECT`), `TEXT` formatting, `IFS`/`SWITCH`,
  array/spill functions, and financial functions; rules using
  them are still refused by name rather than saved dead.
- `XLOOKUP`/`MAXIFS`/`MINIFS` cannot be calculated by
  LibreOffice 24.2 from either format (Excel spelling is
  correct); ODS export names this, XLSX relies on Excel.
- Criteria date operands accept ISO dates only; `DATEVALUE`
  likewise (locale date text stays an honest `#VALUE!`).
- Earlier leftovers unchanged: custom per-icon x14 images and
  data-bar border/direction not carried, stop-if-true cannot
  ride ODS, grouped outline rows/columns import as hidden only,
  merged-cell text ellipsises, rules over 10,000 cells export
  but are not evaluated cell-by-cell.
