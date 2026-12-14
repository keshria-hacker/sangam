# P21-OFFICE — OpenDocument export + office depth (2026-12-14)

Branch `phase21/office`, base `fd52bdd6` (Phase 20 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box.

## Decision: export ODF, all three kinds

Phase 20 made ODT/ODS/ODP open in Sangam and recorded the leftover:
no ODF export. Decided on the merits: **implement honest ODF export
for all three** (ODT documents, ODS sheets, ODP slides). A user whose
school/office runs LibreOffice could bring files in but not take
Sangam work back out in the same format — that asymmetry is exactly
the lock-in Sangam exists to remove. Stdlib zip/XML only
(`backend/odf.py` owns the package shape; writers live with their
models), no new dependency, mirroring what the Word/Excel/PowerPoint
exporters already carry. Anything not carried is named in the export
note, never dropped silently:

- **ODT**: headings, bullet/numbered lists, tables (bold header row),
  real footnotes, inline bold/italic/code, safe links, code blocks,
  rules; sheet artifacts export as a titled table of computed values,
  slides as headed sections with speaker notes labelled.
- **ODS** (`spreadsheet.export_ods`): every sheet, typed cells
  (float/percentage/currency ₹/date/boolean/string), formulas
  translated Excel→OpenFormula token-wise (`excel_formula_to_odf`,
  inverse of P20's importer translator) with cached values, column
  widths, bold header row, frozen panes via settings.xml. Charts,
  filters and print areas are **not** carried yet — the note says so
  and points at Excel. Text that merely starts with `=` stays text.
- **ODP**: markdown decks as title+points pages; drag-editor decks
  positioned (text/shapes/tables), uploaded pictures embedded under
  `Pictures/`, speaker notes as presentation notes. Linked pictures
  are not fetched (note says so, same as PowerPoint); picture
  cropping is not carried (note points at PowerPoint).

Verified against the real app, not only Sangam's importer:
LibreOffice headless converts all four shapes (ODT/ODS/ODP
markdown/ODP deck) to PDF, and recalculates the ODS formulas
(`SUM` 160.5, cross-sheet 42). That check caught a real bug the
round-trip could not: without the `xmlns:of` declaration LibreOffice
reads every formula as Err:510 — now declared and pinned by test.

## Daily-driver depth (no-AI first)

1. **Inline formatting survives export.** Bold/italic/code/links were
   stripped by `_clean_inline` in every format; Word, HTML and ODT
   now render real runs/hyperlinks (`_rich_blocks` + `_inline_runs`).
   Only http/https/mailto become links; other schemes keep just the
   label, so an exported file can never carry a script link. Plain
   formats (PDF/txt/CSV) unchanged.
2. **Markdown speaker notes are real notes.** `> Speaker notes:` lines
   (the form `deck_to_markdown` writes) were becoming visible bullets;
   they now land as PowerPoint/OpenDocument speaker notes, are
   labelled in Word/ODT document form, and `markdown_to_deck` reads
   them back, so deck → Markdown → deck keeps the presenter's words.
3. **A Hindi title keeps its name.** Export filenames keep letters and
   combining marks in any script; the route sends an ASCII fallback
   plus RFC 5987 `filename*`, and the download code parses it.

Export menu (Create hub) gains OpenDocument text/sheet/slides.

## Evidence

- New `tests/test_p21_office.py`: 13 tests, 13/13 failing-first,
  13 passed. Round-trips run through Sangam's own P20 importer
  (`extract_text`, `import_ods`).
- Neighbours: P20/P19/P15/P14/P13/P12/P11 office + P10 sheet/slides +
  P9 exist + document + export/import cluster — 266 passed, 5
  failures all `/dev/shm` disk-full artifacts (database or disk is
  full; pptx picture embed), each re-proven passing standalone.
  Final delta run (P21+P20+P11+P10-sheet) exit 0.
- Ruff: no new findings in touched code; `node --check` clean on both
  touched JS files; `git diff --check` clean.
- LibreOffice headless conversion of ODT/ODS/ODP/deck-ODP to PDF
  clean; ODS formulas recalculate (see decision above).

## Honest leftovers

- ODS charts/filters/print areas and ODP picture cropping: labelled
  in the export note, Excel/PowerPoint carry them.
- ODT/ODP carry no tracked changes or comments (Sangam documents do
  not model them; Word tracked export remains the path).
- Freeze-pane settings.xml follows the LibreOffice view-settings
  shape but was not visually confirmed in the GUI (headless only).
