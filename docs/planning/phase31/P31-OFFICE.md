# P31-OFFICE — unknown-by-name formulas closed (2026-12-16)

Branch `p31-office`, base `eff22c31` (verification + refinement
complete). Counts 729/4/0 unchanged; i18n held; flagged decisions
untouched; local only, no push/packaging. No new dependency, no
UI or CSS change (the grid already shows computed values; the JS
engine is lazy, so first-load is unchanged).

## Audit

P30-OFFICE closed the daily-driver families and recorded the
honest leftovers: volatile/reference functions (`OFFSET`,
`INDIRECT`), `TEXT` formatting, `IFS`/`SWITCH`, array/spill
functions and financial functions were unknown by name. A loan
sheet (`PMT`), a report sheet (`TEXT`, `IFS`) or a
dynamic-range sheet (`OFFSET`, `SORT`) imported with `#NAME?`
cells, and highlight/checking rules using them were refused.
Probing against LibreOffice 24.2.7.2 ground truth also found:
`IFS`/`SWITCH` written bare to XLSX read back `#NAME?` in
LibreOffice (they need Excel's `_xlfn.` prefix, and
`COM.MICROSOFT.` in ODS); the dynamic-array family needs
`_xlfn._xlws.` and LibreOffice 24.2 cannot calculate it from
either format; an external-workbook reference
(`[Book.xlsx]Sheet!A1`) read `#VALUE!` instead of `#REF!`; and
ODS import converted reference brackets inside string literals,
mangling `INDIRECT("[Book]Sheet!A1")` and `TEXT` formats like
`"[Red]0"`.

## What landed (both engines, Python + JS mirror)

- **Logic**: `IFS`, `SWITCH`, `CHOOSE` — lazy like Excel (dead
  branches never evaluate), no-match is `#N/A` (IFS/SWITCH) or
  `#VALUE!` (CHOOSE out of range), `NA()` included.
- **Reference**: `OFFSET` (scalar or bounded range, nested and
  inside `SUM`/`INDEX`/`ROW`), `INDIRECT` (A1 and R1C1,
  sheet-qualified, ranges), `ADDRESS`, `ROWS`, `COLUMNS`,
  `ISREF`. Dynamic references only point inside this workbook:
  another file, a URL or a path is `#REF!`, never opened;
  out-of-sheet is `#REF!`, an over-cap area is `#VALUE!`
  (10,000-cell bound). Rule authoring refuses an external
  `INDIRECT` in plain words ("points to another file, which
  Sangam does not open"), and XLSX/ODS export notes name a
  formula that points to another file. A broken external
  reference in an imported formula reads `#REF!`.
- **TEXT**: number formats (grouping incl. Indian `##,##,##0`,
  percent/per-mille, currency literals and `[$₹-…]` symbols,
  scaling commas, fractions `# ?/?`, scientific, sections
  pos/neg/zero/text, condition sections `[>=100]`, quoted
  literals, `[Red]` colours dropped) and date/time codes
  (`yyyy-mm-dd`, `dd mmm yyyy`, `dddd`, `h:mm:ss AM/PM`,
  elapsed `[h]:mm`; English names, language held). Rounding
  is half-away-from-zero through the decimal spelling.
- **Financial**: `PMT`, `PV`, `FV`, `NPER`, `RATE`, `IPMT`,
  `PPMT`, `NPV`, `IRR`, `XNPV`, `XIRR`, `SLN`, `SYD`, `DDB`
  with Excel sign conventions; `RATE`/`IRR`/`XIRR` solve by
  bounded Newton (100 steps) with a bisection fallback, and
  no-sign-change cashflows are an honest `#NUM!`.
- **Array/spill**: array values carry their shape through both
  engines, so `SORT`, `SORTBY`, `UNIQUE`, `FILTER` (with
  `#CALC!` when nothing matches and no if-empty), `SEQUENCE`,
  `TRANSPOSE`, `TAKE`, `DROP`, `HSTACK`, `VSTACK`, `TOCOL`,
  `TOROW` compose inside `SUM`/`INDEX`/`TEXTJOIN`/criteria and
  lookups; array arithmetic broadcasts (`B1:B4>50` is the mask
  `FILTER` asks for); a spill reference `AA1#` reads the whole
  array a cell's formula produces. Areas are bounded by the
  10,000-cell range cap; circular spill/reference chains are
  `#CIRC!`. A bare multi-cell array in one cell stays an
  honest `#VALUE!` — there is no visual spill into neighbouring
  cells yet, and nothing pretends otherwise.
- **File spellings**: XLSX export prefixes `IFS`/`SWITCH` with
  `_xlfn.` and the dynamic-array family with `_xlfn._xlws.`
  (`TEXT`/`PMT`/`OFFSET` stay bare classic names); ODS export
  writes `COM.MICROSOFT.IFS`/`SWITCH` (LibreOffice's spelling,
  verified by conversion) and preserves `_xlfn._xlws.` names;
  the ODS export note now names the dynamic-array family
  alongside `XLOOKUP`/`MAXIFS`/`MINIFS`, which LibreOffice
  24.2 cannot calculate from ODS. ODS import converts
  reference brackets/namespaces only outside string literals.
- Highlight/checking rule authoring accepts all of the above
  (known-functions list in both engines); the P27–P30 pins
  that used `OFFSET` as the unknown-function example now use
  `WEBSERVICE`, which stays unknown by name — Sangam does not
  fetch from the web in a formula.

## Evidence

- New `tests/test_p31_office.py`: 9 tests (logic laziness,
  reference bounds + external refusal, TEXT formats, financial
  vs LibreOffice values, array composition + spill reference,
  rule authoring, XLSX spelling both ways, ODS spelling +
  note, JS-mirror parity over the same formulas).
- Neighbours via the isolated runner
  (`--cached-embeddings --scratch-dir /dev/shm/p31off`):
  P31+P30+…+P19+P15+P14+P13+P12+P11 office + P10 sheet +
  `test_document.py` — **354 passed**. Ruff clean on the new
  test and `document.py`; `spreadsheet.py` back to its 1
  pre-existing error; `git diff --check` clean; JS parses
  (`node --check`).
- LibreOffice 24.2.7.2 headless, real conversions both ways:
  ground-truth recalculation set the expected values (58 + 27
  + 4 probe formulas). A Sangam-authored workbook (IFS,
  SWITCH, CHOOSE, TEXT, PMT, IRR, OFFSET, INDIRECT, ADDRESS,
  ROWS, SORT, FILTER, NA) exported to XLSX and to ODS and
  recalculated by LibreOffice matches Sangam on every cell
  except `SORT` (`#NAME?`) and `FILTER` (`#VALUE!`) —
  LibreOffice 24.2 has no dynamic-array functions; the Excel
  spelling is correct and the ODS export note names it.
  LibreOffice-written XLSX and ODS of the same workbook import
  back into Sangam with every value intact, `SORT`/`FILTER`
  included (lowercase `_xlfn._xlws.sort` / `COM.MICROSOFT.IFS`
  spellings evaluate).
- Browser probe (headless Chromium, desktop 1280 + phone
  390): the real `spreadsheet_core.js` module evaluated in the
  page gives the same 10 values on both viewports, 0 page
  errors. (Grid UI is unchanged; this probes the engine the
  grid runs.)

## Honest leftovers

- No visual spill: a bare `=SORT(B1:B4)` in one cell is
  `#VALUE!` rather than spilling into the cells below;
  `INDEX`/`SUM`/`AA1#` read the array. `#SPILL!` obstruction
  semantics arrive with visual spill, if ever.
- `SORT`/`UNIQUE`/`FILTER`/`SEQUENCE` and friends cannot be
  calculated by LibreOffice 24.2 from either format (Excel
  spelling is correct); ODS export names this, XLSX relies on
  Excel.
- `LET`/`LAMBDA`, `GETPIVOTDATA`, cube and web functions
  (`WEBSERVICE`) stay unknown by name; rules using them are
  refused by name rather than saved dead. Defined names are
  not carried, so `INDIRECT("SomeName")` is `#REF!`.
- `TEXT` covers the common format subset; exotic codes
  (era letters, locale calendars, `?`-padded fractions beyond
  the simple form) pass through as literal text, and
  month/day names are English while language work is held.
- Earlier leftovers unchanged: criteria/`DATEVALUE` ISO dates
  only, custom per-icon x14 images and data-bar
  border/direction not carried, stop-if-true cannot ride ODS,
  grouped outline rows/columns import as hidden only,
  merged-cell text ellipsises, rules over 10,000 cells export
  but are not evaluated cell-by-cell.
