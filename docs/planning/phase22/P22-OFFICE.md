# P22-OFFICE — ODS charts/filters/print areas + ODP crop (2026-12-14)

Branch `phase22/office`, base `807fb3b5` (Phase 21 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box.

## Closed the Phase 21 leftovers

Phase 21 exported ODS/ODP but labelled three things as not carried.
All three now travel, in the same shapes LibreOffice writes
(reference shapes taken from a LibreOffice conversion of Sangam's
own Excel export):

- **ODS charts** embed as real OpenDocument chart objects
  (`Object N/` subdocuments via `odf.package(objects=...)`, manifest
  entry `application/vnd.oasis.opendocument.chart`), anchored below
  the data like the Excel export. Series/categories point at the
  live cells (bar/line/pie, multi-series, picked non-neighbour
  columns, heading or not, one-column), with a cached local table
  for readers that do not recalculate. Which columns a chart plots
  is now one shared `_chart_layout` used by both the Excel and ODS
  exporters, so the two files cannot draw different charts. A chart
  that plots no numbers is the only omission, named in the note.
- **ODS filter** writes a database range with filter buttons and
  one `contains` condition per saved condition under
  `filter-and`; rows the filter hides carry
  `table:visibility="filter"` so they stay hidden on open (proved
  necessary: LibreOffice does not re-apply the filter by itself).
  Calculation settings declare wildcards/regex off, so a literal
  filter text can never become a pattern.
- **ODS print areas** write `table:print-ranges`.
- **ODP picture crop** writes native `fo:clip`. The clip lengths
  are measured in the picture's *natural* size (pixels at its own
  DPI) — the first attempt measured them against the frame/full
  display size and LibreOffice rendered the picture away entirely;
  a quadrant-picture render pinned the correct space (asymmetric
  crop colour shares matched the expected slice to ~0.005).
  `_image_natural_cm` reads PNG/JPEG/GIF/WebP size+DPI stdlib-only;
  a picture whose size cannot be read keeps no clip and is counted
  in the export note. Original pixels stay in the file, like
  PowerPoint crop.

## Daily-driver depth

- **ODS import reads the sheet back whole**: charts (kind/title/
  range/multi/picked columns, mirroring the XLSX chart import),
  database-range filters (OR filters and non-contains operators
  left behind rather than approximated into hiding different
  rows), print areas, column widths and frozen panes — previously
  all dropped, so an ODS round-trip through Sangam lost them.
- **Picture alt text** travels into ODP (`svg:title`/`svg:desc`)
  and PowerPoint (`descr`) for screen readers.

## Evidence

- New `tests/test_p22_office.py`: 6 tests (5 failing-first; the
  empty-chart note already held), 6 passed. P21's
  labels-what-it-does-not-carry test updated to the new shape.
- Neighbours: P22+P21+P20+P19+P15+P14+P13+P12+P11 office +
  P10 sheet/slides + document + export/import cluster — 282 passed,
  1 failure was that P21 pin (updated; rerun in final delta).
- Real LibreOffice: ODS→PDF shows charts drawn with titles/legends
  (bar multi, pie labels, line picked columns), the filtered row
  hidden, print areas paging as two areas; ODP crop render shows
  exactly the chosen slice; a LibreOffice-resaved ODS re-imports
  into Sangam with charts/filter/print areas intact.
- Ruff: no new findings (2 pre-existing in spreadsheet.py at base);
  `git diff --check` clean.

## Honest leftovers

- Frozen panes: written in the LibreOffice view-settings shape and
  read back by Sangam, but headless LibreOffice drops view settings
  on conversion, so the GUI freeze is still not visually confirmed.
- ODS chart objects carry no replacement preview image
  (`ObjectReplacements/`); LibreOffice draws the object itself.
- ODT/ODP still carry no tracked changes/comments (Sangam documents
  do not model them; Word remains the path).
