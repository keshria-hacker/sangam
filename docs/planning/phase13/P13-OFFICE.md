# P13-OFFICE — Picked chart columns + multi-column filter + print areas + find/replace

Base `0e00e50c` (Phase 12 complete), branch `p13-office`. Counts stay
729 / 4 / 0. No AI needed; safe formula engine unchanged (no eval).
Language held; flagged decisions untouched. Scope decision (delegated,
recorded here): close all three recorded P12 sheet limits in one
coherent mirrored Python+JS batch, plus sheet find & replace as the
one extra daily-driver gap; slides/docs gaps (table block, image
crop, footnotes, track-changes-lite) deferred rather than sprawling.

## Decisions
- **Picked chart columns**: chart `"cols": [2, 4]` compares exactly
  those columns; labels stay the range's first column. One picked
  column = single-series chart of that column (not the last).
  Junk/duplicate/label/out-of-range picks dropped, order kept, cap 8;
  pie drops `cols` (single-series honestly, as with `multi`).
- **Multi-column filter**: normalised `filter` is now a list of
  `{"col", "text"}` conditions and a row must match every one. The
  P12 single dict still reads (one-item list) so saved sheets keep
  working; one condition per column, last given wins, cap 8. This
  deliberately changes the normalised shape — P12 tests updated.
- **Multiple print areas**: `print_areas` list (cap 8, deduped);
  `print_area` is re-derived as the first area on every normalise so
  older readers keep working and the two cannot drift. A lone P12
  `print_area` reads as one area; when both are present the list wins.
- **Find & replace**: literal, case-insensitive, every occurrence in
  typed values only. Formulas are never rewritten (instructions, not
  text) and the UI says so; empty/blank search changes nothing.

## What landed
- Charts: "Only columns" input (e.g. `B, D`, validated against the
  selection with a plain-language message); picked columns follow
  insert/delete column (deleting one drops that series); XLSX export
  writes one native Excel series per picked column and import
  recovers non-neighbour series as `cols` (contiguous stays plain
  multi, as before); grid/print/HTML/PDF legends name only picked
  series (existing multi rendering).
- Filter: Filter button adds/replaces the active column's condition
  and keeps other columns'; empty text removes that column's; status
  line lists every condition; grid, print view and sheet PDF hide
  rows failing any condition (shared `row_hidden_by_filter` /
  `rowHiddenByFilter`); data exports keep every row; XLSX auto-filter
  writes/imports every condition column.
- Print areas: "Print only selection" replaces, "Add print area"
  appends, Clear clears all; status lists areas; print view and
  sheet PDF print each area as its own table (PDF: fresh page per
  area, own heading row, note names every area); XLSX comma-separated
  print areas round-trip; areas follow structural edits.
- Find & replace toolbar (Ctrl+F focuses Find) with an honest count
  ("Replaced in N cells. Formulas were not changed.").
- Agent parity: `create_artifact` description/comments document
  `cols`, list filter and `print_areas`; validators are the shared
  normaliser.
- Genuine bug fixed: deleting a chart/print-area range's first
  row/column collapsed the other dimension (D1:E2 → D2:D2). A shared
  `moved_range`/`movedRange` now shrinks ranges correctly in both
  engines (start edge deleted → next line shifts into its place).

## Evidence
- `tests/test_p13_office.py`: 15 tests, failing-first (14/15 failed
  before implementation) — picked columns data/single/cleaning/
  structural/XLSX/PDF, filter list+legacy/AND semantics/structural/
  XLSX/PDF, print areas model+legacy/structural/XLSX/PDF, find &
  replace (formulas untouched), frontend surface, JS↔Python parity.
- Targeted: p13 + p12 office **27 passed**. Neighbours (p11 office,
  p10 sheet/slides, p9 exist, p10 agent-live, document,
  export/import cluster): 210 passed + 25 `/dev/shm` disk-full
  failures (parallel batches) re-run standalone **153 passed** —
  all green, no genuine failures.
- Frontend modules **155/155 parse + link**; design-slop **0 FAIL /
  1 WARN** (SLOP-07 deliberate); ruff clean on new/updated tests,
  touched backend at/below base counts (spreadsheet 2 vs base 3).
- Browser visual check not run (no live browser in subagent); UI
  verified by surface + parity tests and syntax checks.

## Honest leftovers / deferred
- No secondary axis, stacking, axis titles or data labels; series
  past 8 not drawn/exported; filter is contains-text per column (no
  value dropdowns or comparisons); print areas cap at 8 and charts
  still print after the tables; find & replace has no match-case /
  whole-cell options and does not search formulas or other sheets.
- Slides table block / image crop and document footnotes /
  track-changes-lite remain next office candidates (not sprawled).
