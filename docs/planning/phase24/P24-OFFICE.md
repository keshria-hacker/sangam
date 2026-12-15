# P24-OFFICE — sheet layout and rules survive import (2026-12-15)

Branch `phase24/office`, base `362c93cc` (Phase 23 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency: XLSX
uses the already-required openpyxl, ODS is stdlib zip/XML as before.

## Gap closed

The Phase 23 leftover: merged cells, hidden rows/columns, data
validation and conditional formatting did not survive XLSX/ODS
import (values did; layout/rules did not), and were not labelled
to the user.

## What landed

- **Model (additive, optional)**: a sheet may carry `merges`
  (ranges, non-overlapping, first wins), `hidden_rows`,
  `hidden_cols`, `validations` (list / whole / decimal / date /
  time / text-length / custom, with operator, bounds or choices,
  allow-blank, prompt and error text; a list may read its choices
  from cells) and `conditional` (cell-is / text / formula /
  duplicate / unique, with fill/font/bold/italic). Keys are absent
  when empty, so older workbooks serialise byte-identically. Both
  engines (Python + JS mirror) bound and preserve them through
  normalize and structural edits (insert/delete row/column moves
  merges, hidden lines and rule ranges; a merge shrunk to one cell
  stops being a merge; deleting a hidden line unhides its
  neighbour). Sorting through a merge refuses plainly (like
  Excel); fill skips covered merge cells so no value hides under
  a merge.
- **XLSX import**: merged ranges, hidden rows and grouped hidden
  columns, every validation kind (serial/DATE()/TIME() bounds
  normalised, multi-range rules split, dummy second bounds from
  other writers dropped), and cell-is/formula/text/duplicate/
  unique conditional rules with their colours (theme colours are
  left out rather than guessed).
- **ODS import**: spanned merges with covered cells, collapse
  visibility for rows/columns (filter-hidden rows stay the
  filter's, not double-counted), named content-validations
  referenced per cell (positions coalesced into exact rectangles,
  bounded with a bounding-box fallback for whole-column rules),
  and conditional formatting from calcext ranges when present
  (range-exact, as LibreOffice writes) else style:map positions;
  apply styles are read from both content.xml and styles.xml,
  under internal and display names. Rule formulas written
  relative to a base cell are rebased to the range top-left.
- **Grid UI**: merged cells span (first visible cell carries the
  value when part of a merge is hidden), hidden rows/columns are
  not drawn and are always named in the status line with the way
  back; new plain buttons Merge cells / Unmerge / Hide row /
  Hide column / Show hidden rows/columns (merging over values
  refuses instead of discarding them; hiding everything refuses).
  Arrow keys step over hidden lines and across merges. Checking
  rules are enforced on edit, formula bar, fill and paste with a
  plain message ("B3 must be a whole number between 0 and 100"),
  a choice picker appears for list cells, cells breaking their
  rule get a marker + count, and the active cell's rule is named
  in the status line and tooltip. Highlight rules colour cells
  live (first matching rule wins per property). Print and the
  PDF export follow the grid: hidden lines out, merges spanned,
  highlights coloured, hidden counts named in the PDF note.
- **Export back**: XLSX writes merges, hidden rows/columns,
  validations and conditional rules in Excel's shapes; ODS writes
  spanned + covered cells, collapse visibility, named
  content-validations and both calcext ranges and style:map cell
  styles (the shapes LibreOffice writes). What a format cannot
  carry is named, never silently dropped: CSV/HTML/text/Markdown
  notes name merges, hidden lines and both rule kinds; Excel/ODS
  notes name values sitting inside merged cells, comma choices
  Excel lists cannot hold, and rules too large to mark every
  cell in ODS (carried on filled cells; Excel keeps the range).

## Evidence

- New `tests/test_p24_office.py`: 15 tests, 12 failing-first
  (3 edge tests added with their fixes), 15 passed. Fixtures are
  built in-test, including the exact ODS shapes LibreOffice
  writes and a style:map-only variant.
- Neighbours: P23+P22+P21+P20+P19+P15+P14+P13+P12+P11 office +
  P10 sheet + document + export/import cluster + first-load
  budget — 302 passed (with `--cached-embeddings`; without it,
  2 embedding-environment failures that pass standalone, as in
  P23). First-load 454,989 B gz (<455,000; +38 B of CSS).
- LibreOffice headless, real conversions both ways on a rich
  workbook (merge, hidden row/column, list + whole validations,
  cell-is + formula highlights, plus a Types sheet with decimal/
  date/time/text-length/custom/range-list validations and text/
  duplicate/between highlights): Sangam ODS → LibreOffice XLSX →
  Sangam and Sangam XLSX → LibreOffice ODS → Sangam both keep
  every merge, hidden line, validation and highlight; LibreOffice
  files from the probe import identically; the ODS also converts
  to PDF cleanly.
- Browser probe (Playwright/Chromium, desktop + mobile widths):
  20/20 — merge span, hidden row/column not drawn and named,
  conditional colour computed, invalid markers, validation
  rejection + acceptance, list picker, show-hidden, hide-row,
  unmerge/merge actions, arrow-key merge crossing, saved model,
  no page errors, no sideways scroll at phone width.
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff at base counts (spreadsheet 1 and
  document_export 44 pre-existing, new files clean);
  `git diff --check` clean.

## Honest leftovers

- Colour scales, data bars, icon sets and top-10 conditional
  rules are not carried on import (the values they decorated
  are); theme-coloured conditional styles import without their
  colour. Neither is labelled in the UI yet.
- A validation rule's allow-blank=false does not block clearing
  a cell (deleting is never blocked, as in Excel); formula cells
  are marked when their result breaks a rule, not blocked.
- Conditional/validation rules over more than 10,000 cells are
  not evaluated cell-by-cell in the grid (whole-column rules
  still export; ODS marks filled cells only, named in the note).
- Merged-cell text ellipsises instead of wrapping (first-load
  budget); the full value is in the formula bar and tooltip.
