# P33-OFFICE — name manager, name-fed lists/charts, LAMBDA

Branch `p33-office`, base `97e3c65b` (Phase 32 COMPLETE).
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and the
language hold untouched. RESUME.md / CODEX_PROGRESS.md are the
coordinator's to consolidate.

## Audit

Phase 32 closed defined names + LET + visual spill and left
three named office leftovers: names were not authorable in the
grid (import-only), a defined name could not be a
data-validation list source or a chart source, and LAMBDA read
`#NAME?` (spelling round-tripped). All three were feasible
honestly, so all three landed; no substitute gap was needed.

## What landed

### 1. Name-manager UI

- A **Named ranges** toolbar button opens a panel in the same
  plain-words pattern as Highlight rules / Checking rules
  (DESIGN.md: text button, `aria-expanded` truthful, one
  primary action, destructive Delete separated and named,
  capped list says how many are showing — first 100).
- Fields: Name, Refers to, **Use selected cells** (fills
  `Sheet!$A$1:$B$4`), Where it works (Whole workbook / Only on
  \<sheet\>), Hide it in name lists, Add name / Save name,
  Cancel edit. Every name lists with scope and refers-to in
  plain words (`TaxRate — whole workbook — refers to
  Data!$B$1`), with Chart / Edit / Delete per row. Empty state
  teaches with an example. Delete relies on Undo, like rule
  deletion; the status line says so. Typed words survive a
  refused save; errors name the exact problem (cell-address
  name, formula word, duplicate in scope, unknown sheet,
  unreadable refers-to).
- Authoring APIs mirror backend ↔ JS core:
  `defined_name_from_spec` / `buildDefinedName`,
  `upsert_defined_name` / `upsertDefinedName`,
  `delete_defined_name` / `deleteDefinedName`,
  `defined_name_description` / `definedNameDescription`.
  Workbook and sheet-local names of the same spelling coexist;
  the 500-name cap refuses plainly. No new CSS; the panel
  reuses `.sheet-toolbar` and shared tokens, so first-load and
  the sidebar law are untouched.

### 2. Defined name as validation list source

- Model: list rule `source: "name"`, `values: ["Cities"]` or
  `["Lists!Cities"]`. The Checking-rules source field now
  reads "or choices from cells or a named range" and accepts
  a name the workbook carries; an unknown name refuses
  plainly ("There is no named range \"Nope\" yet — create it
  with Named ranges first…"). Without the workbook's names the
  old refusal stands (existing pins preserved).
- Options read live: editing the named cells or repointing
  the name changes the list; a computed-array name
  (`SORT(...)`) offers its values; a missing/broken/lambda
  name yields no options and never blocks on a guess. Cap
  stays 100, blanks skipped. Description: "one of the values
  in the named range Cities".
- Formats: XLSX `formula1=Cities`; ODS
  `cell-content-is-in-list(Cities)`, sheet-local as
  `Entry.Cities` on export and parsed back dotted or bare
  (LibreOffice writes the bare name for a sheet-local name;
  it resolves on that sheet).

### 3. Defined name as chart source

- Model: chart gains optional `"name"` plus the stored
  `"range"` as last-known cells, and optional `"sheet"` for
  the source sheet. `chart_data` / `chartData` resolve the
  name live, even onto another sheet; a deleted/broken name
  leaves the chart drawing its last cells instead of
  vanishing. The Named ranges panel's **Chart** button creates
  such a chart in one click; the caption reads
  `bar chart · Sales (A5:B7)`.
- Exporters write the resolved cells on the source sheet
  (XLSX chart references and ODS chart addresses); importers
  now capture a cross-sheet chart's source sheet, so the
  chart plots the right cells after a round-trip instead of
  the same address on its own sheet (a pre-existing import
  gap this exposed and fixed).

### 4. Bounded LAMBDA evaluation

- Both engines: immediate call `=LAMBDA(x,x*2)(21)` → 42,
  defined-name lambda `=DoubleIt(21)`, LET-bound lambda,
  closure over LET variables, optional parameters `[y]` with
  `ISOMITTED`, sheet-local lambda and sheet-qualified call
  `=Data!LocalFn(1)`, recursion through a defined name
  (`Fact(5)` → 120), Excel `_xlfn.LAMBDA(_xlpm.x,…)` spelling
  on import, lambda returning an array spills (including via
  a defined name).
- Bounds: call depth 64, 200,000 calls per evaluation;
  exceeding either reads `#CALC!`, never hangs. Uncalled
  lambda in a cell is `#CALC!` (as Excel); wrong arity,
  duplicate parameter and required-after-optional are
  `#VALUE!`; calling a non-lambda or unknown name stays
  `#NAME?`. Authored checking rules may call a named lambda
  and use LAMBDA/ISOMITTED; unknown functions still refuse.
- The P32 pin that expected `#NAME?` for an imported LAMBDA
  now expects 42 — the behaviour change is the point.

## Evidence

- Focused: `tests/test_p33_office.py` + `test_p32_office.py`
  — **24 passed**.
- Neighbours: P33+P32+…+P19+P15+P14+P13+P12+P11 office +
  P10 sheet — **249 passed**. (`test_document.py` was run in
  the same sweep once: 375 passed with 3 failures — 2 chart
  import regressions from this batch, fixed and re-verified;
  1 pre-existing RAG retrieval failure needing an embedding
  network call, unrelated to office.)
- LibreOffice **24.2.7.2** real round-trip: a Sangam workbook
  (workbook + sheet-local name-fed lists, chart from a named
  range on another sheet, `DoubleIt`/`Fact` LAMBDA names, LET)
  exported to XLSX and ODS, converted by LibreOffice
  XLSX→ODS and ODS→XLSX, and re-imported into Sangam. Both
  directions: all 5 names preserved with scope, both
  validation rules preserved as `source: "name"`, chart plots
  Lists!A5:B7 values [10, 20], and LAMBDA/LET spelling
  preserved so Sangam re-evaluates 42 / 120 / 4. LibreOffice
  itself cannot calculate LAMBDA yet (Err:509, probed
  earlier); the ODS export note names LAMBDA and ISOMITTED.
- Browser probe (Playwright Chromium, real grid module +
  stylesheet, 1280px and 390px): **34/34 checks** — panel
  opens with truthful `aria-expanded`, list shows scope,
  invalid/duplicate names refused plainly with typed words
  kept, sheet-local create/edit, chart from name, delete +
  Undo, checking panel mentions named ranges, lambda cells
  calculate, uncalled lambda `#CALC!`, no sideways scroll at
  phone width, no page errors.
- `node --check` both JS files; `git diff --check` clean;
  ruff on touched Python: 1 pre-existing error (PLR0917,
  present on base), none new; new test file ruff-clean.

## Honest leftovers

- The chart's **name itself does not round-trip** through
  XLSX/ODS chart series — the resolved cells and source sheet
  do, so the chart plots the same data; re-linking it to the
  name after import is manual.
- LibreOffice cannot calculate LAMBDA/ISOMITTED (Err:509);
  Excel can. Sangam evaluates both and preserves the spelling
  through LibreOffice files.
- Lambda helper functions (`MAP`, `REDUCE`, `BYROW`,
  `BYCOL`, `SCAN`, `MAKEARRAY`) are not evaluated yet; they
  read `#NAME?` as before.
- Export writes `_xlfn.LAMBDA` but does not rewrite
  parameters to Excel's `_xlpm.` prefix; Sangam reads both
  spellings. Excel accepts the bare-parameter form in
  practice for LET/LAMBDA authored outside Excel, but this
  was not verified against real Excel here.
- A workbook defined name containing a dot (e.g. `My.Name`)
  used as an ODS validation source reads back as
  sheet-qualified (`My!Name`), matching LibreOffice's
  `Sheet.Name` spelling; XLSX is unaffected.
- Unchanged from P32: defined-name relative references read
  as written (no active-cell-relative semantics); hidden flag
  is lost in ODS (the name itself is carried).

## For the coordinator (RESUME Phase 33 wording)

P33-OFFICE: name-manager UI (list/create/edit/delete,
workbook + sheet-local, plain words), defined name as
checking-rule list source and chart source (resolved live,
honest fallback), bounded LAMBDA evaluation in both engines.
Counts stay 729/4/0. Evidence: 24 focused + 249 neighbour
tests passed, LibreOffice 24.2.7.2 round-trip both directions,
Chromium probe 34/34 at 1280/390px.
