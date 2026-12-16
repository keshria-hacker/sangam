# P32-OFFICE — defined names, LET, visual spill (2026-12-16)

Branch `p32-office`, base `d7a7f4d4` (Phase 31 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions
untouched; local only, no push/packaging. No new dependency.
The JS engine stays lazy; one CSS line (`.sheet-spill`).

## Audit

Phase 31 left three honest leftovers: no visual formula spill
(a bare `=SORT(...)` read `#VALUE!`), and `LET`/`LAMBDA`/
defined names unknown by name. Probing first found the real
cost: a workbook naming its tax rate or price range imported
from XLSX or ODS with the names **silently dropped** and every
formula using them reading `#NAME?`. Unseen-state hunting
(empty/corrupt/huge/unicode across sheet/document/slide
import-export) also found: inserting a row shifted qualified
references to *other* sheets (`Other!A5` became `Other!A6`);
fill/sort rewrites mangled a defined name starting like a
reference (`Q1Sales`); unicode sheet names and defined names
(डेटा, कुल — combining marks are not `\w`) read `#VALUE!`;
and a LAMBDA cell degraded to plain text on ODS export.
Document/slide empty/corrupt/huge/unicode states were already
honest (plain refusals, no crashes) and needed no change.

Ground truth, LibreOffice 24.2.7.2 headless: defined names
calculate from both XLSX and ODS (workbook, sheet-local,
range, expression, constant, `INDIRECT("TaxRate")`); LET and
LAMBDA are preserved as `_xlfn.` spellings but read `#NAME?`
— LibreOffice cannot calculate them yet. ODS writes local
names as `table:named-expressions` inside the table, global
ones under the spreadsheet; formulas reference names bare.

## What landed (both engines, Python + JS mirror)

- **Defined names**: workbook model gains optional `names`
  (`{name, ref, sheet?, hidden?}`, absent when empty, cap
  500). Names evaluate bare, sheet-qualified (`Data!LocalRate`),
  in aggregates, `INDEX`/`OFFSET`/`ROW`/`ROWS`/`ISREF`, and
  through `INDIRECT("Prices")`. Sheet-local shadows workbook;
  a local name does not leak to other sheets (`#NAME?`).
  Circular names read `#CIRC!`, a deleted target `#REF!`, an
  external-file name is never opened (`#REF!`). Invalid names
  (cell-reference spellings like `TAX2024`, `TRUE`, known
  functions, `_xlnm.*` built-ins) are not carried; print
  area/titles keep riding their own keys. XLSX import/export
  via openpyxl defined names (global + `localSheetId`, hidden
  preserved); ODS import/export via named-range /
  named-expression. A name whose expression cannot ride in a
  file is named in the export note, never written broken.
  Structural edits shift name references with their cells.
- **LET**: `LET(name, value, ..., calculation)` in both
  engines — later values use earlier names, LET shadows a
  defined name, an array result spills. Bad shapes are honest
  `#VALUE!`/`#NAME?`. XLSX spelling `_xlfn.LET`, ODS spelling
  preserved as `_xlfn.LET` with the export note naming LET
  alongside the dynamic-array family (LibreOffice cannot
  calculate it yet; Excel and Sangam can). `LAMBDA` stays
  unknown by name, but `LAMBDA(x,x*2)(21)` now parses, reads
  `#NAME?`, and round-trips its spelling instead of
  degrading to text.
- **Visual spill**: a bare array formula spills into the
  empty cells below/beside it in both engines. The anchor
  shows the top-left value; spilled cells read back through
  references and ranges (`=A2+10`, `SUM(A1:A3)` over a spill);
  a filled cell, merged cell, earlier spill, or the sheet
  edge in the way makes the whole spill honest `#SPILL!`
  (the spill reference `A5#` reads the same). The grid shows
  spilled values in secondary ink with a plain-words title
  ("Spilled from A1 — edit A1 to change these values") and a
  status note; a blocked anchor explains itself in plain
  words. CSV/HTML/PDF rectangles cover spilled values past
  the last filled cell. Only formulas that could return an
  array are evaluated as anchors, so ordinary sheets pay one
  cached parse per formula and nothing more.
- **Rule authoring**: LET and defined names work in
  highlight/checking rules; when the caller passes the
  workbook's names (the grid does), a bare name the workbook
  does not carry is refused in plain words instead of saving
  a dead rule.
- **Fixes from the hunt**: structural edits shift only
  references pointing at the edited sheet (JS also gained
  other-sheet qualified shifting, which it lacked); fill and
  sort rewrites no longer mangle names like `Q1Sales`;
  unicode identifiers/sheet names with combining marks parse
  in both engines.

## Evidence

- New `tests/test_p32_office.py`: 11 tests (name scopes,
  name edges, LET, spill land/block/overlap/bounds, XLSX and
  ODS round-trips, rule authoring, structural edits, unseen
  states, JS-mirror parity). One P31 pin updated: bare
  `=SORT(...)` with a filled cell below is now `#SPILL!`,
  not `#VALUE!`.
- Neighbours via the isolated runner
  (`--cached-embeddings --scratch-dir /dev/shm/p32office`):
  P32+P31+…+P19+P15+P14+P13+P12+P11 office + P10 sheet +
  `test_document.py` — **365 passed**. Perf/stress/export
  neighbours (`test_p20_perf_stress`, `test_p10_stress`,
  `test_export_import_cluster`, `test_opt8_frontend_perf`) —
  **80 passed**. (One neighbour run mid-batch failed 10
  tests with truncated-XML errors while `/dev/shm` was full
  from parallel batches; re-run with room: all green.)
- Ruff: `spreadsheet.py` back to its 1 pre-existing error;
  new test clean; `git diff --check` clean; JS parses
  (`node --check` both files).
- LibreOffice 24.2.7.2, real conversions both ways: a
  Sangam-authored workbook (TaxRate, Prices, Double,
  LocalRate, Flat constant, LET, INDIRECT, SORT spill)
  exported to XLSX and ODS recalculates in LibreOffice
  matching Sangam on every name cell; only LET and SORT read
  `#NAME?` there (named in the ODS export note). LibreOffice-
  written XLSX and ODS of the same file import back with all
  values and the spill intact (LibreOffice turns the global
  expression name `Double` into per-sheet local copies on
  ODS→XLSX; Sangam reads what it wrote, values unchanged).
- Browser probe (headless Chromium, desktop 1280 + phone
  390, real grid module + stylesheet): spilled cells show
  their values with the spill class and plain-words title,
  the defined name and LET cells compute, the blocked anchor
  shows `#SPILL!` with its explanation, 0 page errors on
  both viewports. Text-only; no screenshots.

## Honest leftovers

- `LAMBDA` values are not evaluated: a lambda cell or a
  lambda defined name called as a function reads `#NAME?`
  (spelling round-trips). `GETPIVOTDATA`, cube and web
  functions stay unknown by name.
- Defined-name relative references read as written; Excel's
  active-cell-relative offset semantics are not reproduced.
  A name cannot yet be a validation list source or a chart
  range, and there is no name-manager UI — names arrive by
  import and survive editing/export, but are not authorable
  in the grid yet. Hidden names lose the hidden flag in ODS
  (the name itself is carried).
- LET duplicate-name and function-named variables follow
  Sangam's reading (later binding wins; `rate` as a LET
  variable is refused only if it is a known function name
  in a defined name, not in LET) — LibreOffice cannot
  confirm LET semantics yet.
- Spill: an anchor whose input is its own spill area reads
  the pre-spill empty value instead of Excel's circular
  error; a spill into a merged area is always `#SPILL!`.
- Earlier leftovers unchanged: criteria/`DATEVALUE` ISO
  dates only, custom per-icon x14 images and data-bar
  border/direction not carried, stop-if-true cannot ride
  ODS, grouped outline rows/columns import as hidden only,
  merged-cell text ellipsises, rules over 10,000 cells
  export but are not evaluated cell-by-cell, `TEXT` exotic
  format codes pass through as literal text.

## Doc updates for the coordinator

- RESUME.md Phase 32 section: defined names + LET + visual
  spill landed; remove "no visual formula spill; LET/LAMBDA/
  defined names unknown" from honest leftovers, replace with
  the leftovers above (LAMBDA values, no name-manager UI).
- ARCHITECTURE.md: workbook JSON gains optional `names`;
  evaluator gains spill overlay. CHANGELOG.md: user-facing
  line for named ranges, LET, and spilling formulas.
- Counts stay 729/4/0; no requirement status change claimed.
