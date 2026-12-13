# P11-OFFICE — Spreadsheet / slides / documents depth

Base `b4aeebdd` (Phase 10 complete), branch `p11/office`. Counts stay
729 / 4 / 0. No AI needed for anything here; the safe formula engine
still has no eval anywhere.

## What landed

### Spreadsheet
- **Charts**: bar / line / pie from a selected range (labels in the
  first column, numbers in the last, heading row names the chart).
  Stored on the sheet (`charts: [{id, kind, title, range}]`, max 12),
  read live from the cells, rendered as paper-toned SVG in the grid,
  drawn as vector graphics in the sheet PDF, embedded as SVG in the
  HTML export, and exported as **native Excel charts** in XLSX
  (anchored below the data). XLSX import reads charts back
  (kind/title/range, best-effort) and freeze panes.
- **Freeze panes**: `freeze_rows` / `freeze_cols` on the sheet;
  "Freeze here" pins rows above / columns left of the active cell
  (sticky in the grid), "Unfreeze" clears. XLSX export writes the real
  freeze (previously a hardcoded A2) plus A4 fit-to-width print setup,
  repeating heading row, header/footer page numbers.
- **Sort**: A→Z / Z→A on the selection by the active column, optional
  heading row, blanks last in both directions, stable. Formula
  references to moved cells follow them (own-row totals and outside
  references stay correct; spans over sorted rows stay spans).
- **Filter**: view-only "show rows with …" on the active column with a
  hidden-row count in the status line; "Show all rows" clears.
- **Print view**: Print button opens a clean table + charts page
  (repeating heading row) and prints. Sheet PDF export is now a real
  print layout: title, shaded repeating heading row, ruled rows,
  "Page X of Y", landscape when wide, charts drawn after the table.
  DOCX sheet export bolds the heading row and repeats it per page.
- **Templates**: Monthly budget (pie chart included), Marks sheet
  (total / average % / grade formulas + bar chart of totals),
  Inventory (value + "Order soon" stock note). Mirrored in backend
  (`spreadsheet_template`) and browser core (`sheetTemplate`); the hub
  templates create real workbooks, not CSV.
- **Evaluator fix**: empty cells compare like Excel (`=IF(B2="","",…)`
  on blanks, `5=""` is false) in both engines — the templates needed
  it, user formulas benefit.
- Chart ranges and freeze lines follow insert/delete row/column; a
  chart whose whole range is deleted goes with it.

### Slides
- **Layouts**: New part (section band), Quote, Compare two ways,
  Picture and words (picture-left) — backend `LAYOUTS`/`layout_blocks`
  and editor in agreement.
- **Sangam artwork insert**: pick any scene/devotional/welcome artwork
  and add it to the slide; stored in the deck as a picture so
  PowerPoint/PDF exports embed it like an uploaded photo. (Picture
  insert from files already existed.)
- **PDF handout**: new export format `handout` — two slides per A4
  page with speaker notes and ruled lines, page numbers; works for
  deck JSON and old markdown decks, refuses honestly for non-slides.
  In the hub Export menu for slides only.
- **Templates**: Lesson slides, Project report slides.

### Documents
- **Templates**: Letter, Leave application, Notice, Resume (with
  education table) in the Create hub.
- **Insert tools**: Heading / Bold / List / Insert table at the cursor
  for document/spec editors.
- **Print with page setup**: A4 or Letter, normal/narrow/wide margins,
  prints the rendered preview on paper styling.

### Agent parity
- `create_artifact` tool description + comments now document workbook
  JSON (cells, freeze, charts) and deck JSON (new layouts), so any
  model can create the same shapes the UI edits; the existing
  validators already enforce them on save.

## Evidence
- `tests/test_p11_office.py`: 11 tests — chart model/data/structural
  follow, XLSX chart+freeze round-trip, sheet PDF/HTML charts, sort
  formula-following, empty-cell comparisons, templates compute with
  zero error cells, new layouts, handout pagination/notes/refusal,
  frontend surface, JS↔Python parity via node.
- Targeted run: **68 passed** (p11_office + p10_sheet + p10_slides +
  p9_exist + p10_stress), isolated runner, cached embeddings.
- `node --check` clean on all four touched JS modules. Ruff on touched
  Python: 60 findings vs 54 pre-existing in the same three backend
  files (rest is the pre-existing export-dispatch complexity).

## Honest leftovers / deferred
- Chart series are single-series (labels + one number column); no
  multi-series, axis titles, or data labels beyond pie legend.
- XLSX chart import is best-effort: the imported range starts at the
  first data row (heading excluded by openpyxl), title/kind preserved.
- Filter is view-only and single-column (not saved in the workbook);
  no per-column value dropdowns.
- Document page setup applies to the print view; the PDF export keeps
  its standard A4 layout. No in-editor page ruler/margin preview.
- Slide table block kind not added (comparison layout covers the
  common case); artwork insert stores a JPEG copy in the deck
  (deck-size caps still apply).
- Browser visual check not run in this batch (no live browser in the
  subagent); UI verified by surface tests + syntax + parity tests.
