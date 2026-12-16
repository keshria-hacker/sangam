# P34-OFFICE — LAMBDA helpers, chart name round-trip

Branch `p34-office`, base `552c7cc7` (Phase 33 COMPLETE).
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and the
language hold untouched. RESUME.md / CODEX_PROGRESS.md /
ARCHITECTURE.md are the coordinator's to consolidate.

## Audit

Phase 33 left three named office leftovers: the LAMBDA helper
family (`MAP`, `REDUCE`, `BYROW`, `BYCOL`, `SCAN`,
`MAKEARRAY`) read `#NAME?`, a named chart's name itself did
not round-trip through XLSX/ODS series (the resolved cells
did), and defined-name/LAMBDA edges around the helpers were
unproven. All three were feasible honestly, so all three
landed. The browser probe also exposed a real UI defect
(below), fixed in the same batch.

## What landed

### 1. LAMBDA helper family, both engines

- `MAP(array, ..., lambda)` element by element (several
  arrays must share one shape), `REDUCE(initial, array,
  lambda)` row by row to one total, `SCAN` the same keeping
  every step, `BYROW`/`BYCOL` one result per row/column
  (the lambda receives the row/column as an array, so
  `SUM(r)` works), `MAKEARRAY(rows, cols, lambda(r,c))`
  1-based. Results spill and compose (`SUM(MAP(...))`,
  `INDEX(BYCOL(...),1,2)`).
- The lambda may be written there, LET-bound, a defined
  name (`MAP(B1:B3,DoubleIt)`), or sheet-qualified
  (`MAP(B1:B2,Data!LocalFn)`); optional parameters read
  `ISOMITTED` inside a helper; helpers nest; a defined name
  may hold a computed `MAP(...)` array or a lambda that
  `REDUCE`s its argument. Excel's stored spelling
  (`_xlfn.MAP`, `_xlpm.x`) reads the same.
- Bounds and honest errors, identical in Python and JS:
  at most 10,000 result cells (the shared array cap) and
  the existing lambda depth (64) / call (200,000) caps;
  wrong argument count, shape mismatch and lambda arity
  are `#VALUE!`; a non-lambda where a lambda belongs, or a
  lambda/array where one value belongs, is `#CALC!`; an
  unknown name stays `#NAME?`; an error cell inside an
  array argument stops the helper with that error, as
  `SUM` over the same range does. A name cycling through a
  helper reads `#CIRC!`.
- Authoring honesty: `MAP` and friends cannot be defined
  names ("already a formula word", plain refusal); checking
  rules may use helpers with a known lambda name, and an
  unknown lambda name still refuses plainly. The Named
  ranges panel hint now teaches the family in one plain
  sentence with an example.
- Files: XLSX writes `_xlfn.MAP` etc. (Excel's spelling);
  ODS writes the same `_xlfn.` spelling and the export
  note names the helpers LibreOffice cannot calculate.

### 2. Chart name round-trip through XLSX/ODS

- Export still writes each series as the resolved cells —
  verified below that LibreOffice drops a series written
  as a name, so cells are the only spelling every reader
  plots. The name definition itself already travelled.
- Import now re-links: a chart whose plotted cells exactly
  match the cells one defined name points at comes back
  reading that name live (repointing the name moves the
  chart), in both XLSX and ODS, including through
  LibreOffice conversions. A chart whose name table extends
  further right than the plotted columns (picked/multi)
  also re-links, with its plotted columns pinned so the
  plot does not change. When two names point at the same
  cells the link is ambiguous and is not guessed — the
  chart keeps plotting its cells, unlinked. Lambda/constant
  names never link (they point at no cells); pie charts
  never take the wider-table link.
- A series that references a defined name directly —
  Excel's `Book.xlsx!SalesValues` workbook-name spelling,
  `Sheet!Name`, a bare ODS name address — resolves to the
  cells that name points at, so such charts import plotting
  the same data (and re-link to a whole-table name when one
  matches exactly). The chart's own name is never set to a
  series name: in Sangam a chart name means the whole
  table, not one series column.

### 3. Panels that stood open (probe-found defect)

- `.sheet-toolbar{display:flex}` outranked the browser's
  `[hidden]` rule, so the Highlight rules, Checking rules
  and Named ranges panels were always expanded in the grid
  whatever `aria-expanded` said. One CSS rule
  (`.sheet-toolbar[hidden]{display:none}`) makes hidden
  mean hidden; no layout, sidebar, composer or tab-strip
  law touched (Phase 23 UI laws and DESIGN.md followed:
  plain language first, no new CSS beyond the fix).

## Evidence

- Focused: `tests/test_p34_office.py` (10 tests) +
  `test_p33_office.py` — **23 passed**.
- Neighbours: P34+P33+…+P19+P15+P14+P13+P12+P11 office +
  P10 sheet — **259 passed**; with `test_document.py` in
  the same sweep **387 passed**, 1 failure — the
  pre-existing RAG retrieval test needing an embedding
  network call, unrelated to office (same failure P33
  recorded).
- LibreOffice **24.2.7.2** real round-trip, both ways: a
  Sangam workbook (named chart on another sheet, all six
  helpers, `DoubleIt`) exported to XLSX and ODS, converted
  by LibreOffice XLSX→ODS and ODS→XLSX, re-imported into
  Sangam. Both directions: the chart returns with
  `name: "Sales"`, range A5:B7, values [10, 20]; helper
  spelling is preserved (lowercased by LibreOffice) and
  Sangam re-evaluates every helper (MAP 20/40, REDUCE 30,
  SCAN 10/30, BYROW 10/20, BYCOL 30, MAKEARRAY 102,
  DoubleIt 42). LibreOffice itself cannot calculate LAMBDA
  or the helpers yet — it shows `#NAME?` for the helpers
  and `Err:509` for a named lambda; the ODS export note
  names them.
- Series-as-name probe: rewriting a chart's series to
  reference `SalesValues`/`SalesLabels` and converting
  with LibreOffice both ways drops the series entirely
  (categories resolve to cells, values vanish, chart
  empty) — which is why export writes cells and import
  re-links, rather than writing the name into the series.
  Sangam's own import of those same files resolves the
  series names to cells and re-links `Sales`.
- Browser probe (Playwright Chromium, real grid module +
  stylesheet, 1280px and 390px): **28/28 checks** —
  helper cells calculate and spill, non-lambda helper
  reads `#CALC!`, chart caption `bar chart · Sales
  (A5:B7)`, all three panels start hidden (the fix above),
  Named ranges opens with truthful `aria-expanded` and a
  visible panel, helper hint in plain words, name list
  shows scope, no sideways scroll at phone width, no page
  errors.
- `node --check` both JS files; `git diff --check` clean;
  ruff on touched Python: 1 pre-existing error (PLR0917,
  present on base), none new; new test file ruff-clean.

## Honest leftovers

- LibreOffice cannot calculate LAMBDA or its helpers
  (`#NAME?`/`Err:509`, verified); Excel can. Sangam
  evaluates both and preserves the spelling through
  LibreOffice files. A chart whose series reference a
  name directly loses its series in a LibreOffice
  conversion (verified both ways) — Sangam-written files
  are unaffected because their series are cells.
- Two defined names pointing at exactly a chart's cells:
  the chart imports unlinked rather than guessing which
  name it followed. A chart whose heading row is a literal
  series title (not a cell) imports without the heading
  row, so it cannot exact-match a name that includes the
  heading and stays unlinked; it still plots its cells.
- Helper results are one value per cell: a lambda
  returning an array inside MAP/BYROW/SCAN/MAKEARRAY is
  `#CALC!`, as in Excel. REDUCE may return an array total.
- Unchanged from P33: export does not rewrite LAMBDA
  parameters to Excel's `_xlpm.` prefix (Sangam reads both;
  not verified against real Excel here); a dotted workbook
  name used as an ODS validation source reads back
  sheet-qualified; defined-name relative references read
  as written; the hidden flag is lost in ODS.

## For the coordinator (RESUME Phase 34 wording)

P34-OFFICE: LAMBDA helper family (MAP/REDUCE/SCAN/BYROW/
BYCOL/MAKEARRAY) in both engines with bounded honest
errors, chart name re-links on XLSX/ODS import (exact or
wider-table match, ambiguous never guessed; series that
reference a name resolve to cells), panels-hidden CSS fix.
Counts stay 729/4/0. Evidence: 10 new + 259 neighbour tests
passed, LibreOffice 24.2.7.2 round-trip both directions
(chart name + helper spelling preserved, LO cannot
calculate helpers), Chromium probe 28/28 at 1280/390px.
