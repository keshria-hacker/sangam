# P12-OFFICE — Multi-series charts + saved filter + print area + Contents

Base `92bd8167` (Phase 11 complete), branch `p12/office`. Counts stay
729 / 4 / 0. No AI needed for anything here; the safe formula engine
still has no eval anywhere. Language work held; flagged decisions
untouched.

## What landed

### Multi-series charts (the named P11 leftover)
- Opt-in per chart: `"multi": true` on a bar/line chart compares
  **every number column after the labels** as its own named series
  (heading row names them; max 8 series, 100 points). Charts saved
  before P12 have no flag and keep their exact meaning (labels + last
  number column — the marks sheet still charts its Total column).
  **Pie stays single-series honestly**: the flag is dropped on save
  and the grid hint says a pie uses the last number column.
- Missing/text cells are gaps, never plotted as zero; a row stays
  while any series has a number; line segments break at gaps.
  `chart_data`/`chartData` now return `series: [{name, values}]`
  (`values` mirrors the first series for older readers), mirrored in
  Python and the browser core.
- Rendering everywhere: grouped bars / one line per series with a
  legend in the grid SVG, the print view, the HTML export SVG and
  the vector sheet PDF. Single-series look unchanged.
- XLSX: a multi chart exports as a **native Excel multi-series
  chart** with legend; import reads **all** series back (was first
  only) and recovers the heading row from the series-title reference
  (P11 lost it). Single/pie round-trip as before.
- UI: "Compare all number columns" checkbox (on by default) next to
  Add chart; chart caption names the compared series. Marks template
  gains a "Subject marks" multi chart beside "Total marks".
- Agent parity: `create_artifact` description/comments document
  `multi`, `filter` and `print_area`; validators enforce the shapes.

### Saved filter (P11 leftover: filter was view-only)
- `filter: {col, text}` saved on the sheet; Filter / Show all rows
  commit it, it restores on open and per sheet, the status line says
  "Saved filter on column X: N rows hidden".
- Follows insert/delete column (deleting the filter column clears
  it). Grid and print (print view + sheet PDF) hide filtered rows
  like Excel; **data exports keep every row** and the PDF note states
  the filter hid N rows. XLSX exports a real auto-filter
  ("contains" = `equal` with `*wildcards*`) and imports it back
  best-effort (first contains, else first exact value).

### Print area
- `print_area: "A1:C9"` saved on the sheet; "Print only selection" /
  "Clear print area" in the toolbar, shown in the status line,
  follows structural edits (deleting it whole clears it).
- Respected by the print view, the sheet PDF (heading = first print
  row, repeated per page, honest note) and XLSX `print_area`
  export/import. Charts still print after the table.

### Document Contents
- Doc/spec editor gains a **Contents** button: a calm paper list of
  the document's headings (indented by level), rebuilt from the
  current text each time it opens; click jumps the cursor there.
  Empty state explains the Heading button in plain words.
- HTML export of a document with 2+ headings gets a Contents list
  with `#part-N` jump links and matching heading ids (escaped).

## Evidence
- `tests/test_p12_office.py`: 12 tests, failing-first (12/12 failed
  before implementation) — multi data/gaps/headingless/cap, legacy +
  pie stay single, XLSX multi round-trip (2 native series, legend,
  heading recovered), PDF/HTML legend + gap-broken lines, marks
  template, filter/print-area model + structural follow, XLSX
  auto-filter/print-area round-trip, PDF respects both with note,
  HTML Contents anchors, frontend surface, JS↔Python parity via node.
- Targeted run: **117 passed** (p12_office + p11_office + p10_sheet
  + p10_slides + p9_exist + p10_stress + p11_stress_docs +
  p10_agent_live), isolated runner, cached embeddings.
- Frontend: `node --experimental-vm-modules
  scripts/check_frontend_modules.mjs` — **155/155 parse + link**.
  Design-slop **0 FAIL / 1 WARN** (SLOP-07 deliberate, as before).
  Ruff on touched Python: 188 = pre-existing baseline in the same
  files; new test file clean.

## Honest leftovers / deferred
- Multi-series is contiguous columns only (labels + the next columns);
  no picking non-adjacent series, no secondary axis, no stacking,
  axis titles or data labels. Series past 8 are not drawn/exported.
- A multi chart whose first data row contains a text cell in a series
  column is read as a heading row (same ambiguity Excel has).
- Filter is still single-column contains-text (now saved); no
  per-column value dropdowns or multi-column filters. XLSX import of
  exact-value filters approximates as contains.
- Print area is one rectangle; charts print after the table even if
  anchored outside it. Document page setup still print-view only
  (P11 leftover, unchanged).
- Browser visual check not run in this batch (no live browser in the
  subagent); UI verified by surface tests + syntax + parity tests.
