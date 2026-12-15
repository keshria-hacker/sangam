# P25-OFFICE — graded highlight rules survive import (2026-12-15)

Branch `phase25/office`, base `728c9ff1` (Phase 24 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency: XLSX
uses the already-required openpyxl, ODS is stdlib zip/XML as before.

## Gap closed

The Phase 24 leftover: colour scales, data bars, icon sets and
top-10 conditional rules were not carried on XLSX/ODS import (the
values they decorated were), and were not labelled in the UI.

## What landed

- **Model (additive, optional)**: `conditional` gains five kinds —
  `colour_scale` (2–3 stops, each min/max/number/percent/
  percentile/formula with its colour), `data_bar` (colour,
  negative colour, min/max bounds, show-value, bar lengths, axis),
  `icon_set` (set name, 2–5 thresholds with their ≥/> choice,
  reverse, show-value), `top10` (rank, percent, bottom) and
  `average` (above/below, equal, standard deviations — the same
  family, found dropped the same way). Keys are absent when empty,
  so older workbooks serialise byte-identically. Both engines
  (Python + JS mirror) bound and preserve them through normalize
  and structural edits (insert/delete row/column moves the ranges).
- **Evaluation**: one graded evaluator per engine, first matching
  rule wins per property as before. Colour scales blend between
  stops (percentile = Excel PERCENTILE.INC interpolation); data
  bars carry a signed fraction (negative bars grow the other way
  in the negative colour); icons pick by threshold, reversed sets
  flip; top-10 keeps every tie at the cut and percent rounds down
  (verified against LibreOffice's own rendering: bottom 20% of 12
  values lights 2 cells); average honours equal and std-dev.
  Rules over more than 10,000 cells are still not evaluated
  cell-by-cell (whole-column rules still export).
- **XLSX import/export**: colorScale / dataBar / iconSet / top10 /
  aboveAverage read and written in Excel's shapes, mixed threshold
  types and ≥/> preserved. A data bar's negative colour and axis
  live in an Excel extension the writer cannot emit, so the export
  note names that (the bars themselves export; ODS keeps them).
- **ODS import/export**: calcext color-scale / data-bar / icon-set
  elements and top-elements / bottom-percent / above-average /
  below-equal-average condition values, in the exact shapes
  LibreOffice writes (captured live). Reversed icon order, hidden
  icon values and std-dev average rules are written into the file
  but LibreOffice ignores them in ODS (verified live), so the ODS
  export note names that limit instead of dropping silently.
- **Grid UI**: colour scales colour cells live; data bars draw
  behind the value (negative bars from the middle); icons draw as
  small plain SVG shapes in the set's red/amber/green order
  (arrows turn, rating/quarters fill, flags and traffic lights
  keep their shape) — no emoji, no new CSS (first-load unchanged
  at 454,951 B gz). A rule that hides its values hides them in the
  grid, print and PDF. The status line names the sheet's highlight
  rules in plain words ("a colour scale on A1:A12, data bars on
  B1:B12, …") and checking-rule count; new plain buttons Remove
  highlight rules / Remove checking rules clear imported rules
  (Undo brings them back) — before this there was no way to remove
  an imported rule in the UI at all. Cell tooltips name the rules
  covering the cell. Print follows the grid; the PDF export draws
  scale/top/average fills, data bars and icon dots.
- **Export notes**: CSV/HTML/text/Markdown already named highlight
  rules as not carried; that now covers the graded kinds too.

## Evidence

- New `tests/test_p25_office.py`: 11 tests, 11 failing-first,
  11 passed. Fixtures built in-test, including the exact calcext
  shapes LibreOffice writes and a JS-mirror agreement test.
- Neighbours: P25+P24+P23+P22+P21+P20+P19+P15+P14+P13+P12+P11
  office + P10 sheet + document + export/import cluster +
  first-load budget — 318 passed. (13 document OCR tests first
  failed with "No space left on device" while other batches filled
  the shared /dev/shm; all 13 pass on re-run once space freed.)
  First-load 454,951 B gz (<455,000, unchanged — spreadsheet JS is
  lazy and no CSS was added).
- LibreOffice headless, real conversions both ways on a workbook
  with all seven rules (3-stop percentile colour scale, data bar,
  traffic-light icons, top-3, bottom-20%, above-average, reversed
  5-rating icons with hidden values): Sangam XLSX → LibreOffice
  ODS → Sangam and Sangam ODS → LibreOffice XLSX → Sangam both keep
  every rule with its stops/bounds/thresholds/colours; the only
  losses are LibreOffice's own (it drops reversed icon order in
  ODS and hidden icon values on the ODS→XLSX leg, both named in
  Sangam's ODS export note). The ODS also converts to PDF cleanly.
- Browser probe (Playwright/Chromium, desktop + phone widths):
  colour-scale endpoint colours computed exactly, data-bar
  gradient present, 24 icon shapes drawn, hidden icon values
  hidden, top-3 fill computed, status line names the rules,
  Remove highlight rules clears them from the saved model, no
  page errors, no sideways scroll at phone width.
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff at base counts (spreadsheet 1 and
  document_export 44 pre-existing, new test file clean);
  `git diff --check` clean.

## Honest leftovers

- Theme-coloured conditional styles still import without their
  colour (the rule and its other style parts survive; resolving
  theme + tint needs the workbook theme, not guessed).
- Authoring new highlight/checking rules in the UI is still not
  offered — imported rules render, are named, can be removed, and
  export back, but creating one from scratch is a future batch.
- Icon shapes are faithful in order and colour, not pixel copies
  of Excel's artwork; PDF icons are coloured dots.
- A validation rule's allow-blank=false still does not block
  clearing a cell, and merged-cell text still ellipsises (P24
  leftovers, unchanged).
