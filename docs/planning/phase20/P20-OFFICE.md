# P20-OFFICE — OpenDocument import + DOCX extras (Phase 20)

Branch `phase20/office`, base `2acee703`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge,
no white-box/black-box. No route/table/Alembic change. All no-AI,
local, weak-laptop safe: ODF is zip + XML, read with the stdlib —
no new dependency, same zip/text caps as the other Office formats.

## Audit (the Phase 19 leftovers, proven)

P19-OFFICE recorded three honest leftovers: DOCX text boxes, endnotes
and comments not extracted; ODT/ODS/ODP not accepted uploads; XLSX
formula cells with no cached value reading as empty. All three are
daily-driver gaps — LibreOffice is the free office suite a no-money
user actually has, reviewers live in comments, and generator-written
Excel files carry no cached formula values.

## Landed (failing-first: 14 of 15 new tests failed before)

- **ODT/ODS/ODP extraction** (`backend/document.py`, the one extractor
  behind chat attachments, Files, artifacts and knowledge sync):
  headings, paragraphs, lists and tables (Markdown rows, in document
  order) for ODT, with page header/footer from `styles.xml`, text
  boxes, and footnotes/endnotes/comments collected and labelled —
  never spliced into the sentence they annotate, and tracked-changes
  deleted text never leaks. ODS keeps sheet names, typed cells
  (number/percent/currency/date/time/boolean), formula cells with no
  cached value shown as their formula, and the million repeated
  empty rows/columns every ODS declares as padding never expand;
  caps and honest truncation notes mirror XLSX (50 sheets, 200 rows,
  256 columns). ODP keeps page order, tables, and speaker notes
  labelled as notes. A corrupt or content-less ODF file says so
  instead of extracting to empty.
- **Accepted everywhere an upload is accepted**: config allow-list,
  exact libmagic MIME types (the stored ODF mimetype member — not a
  generic zip allowance), Files kinds (documents/data), knowledge
  folder sync, chat + Files accept lists, file icons, palette search
  extensions.
- **ODS spreadsheet import** (`backend/spreadsheet.py`): an .ods opens
  as an editable workbook — every sheet, typed values with formats,
  formulas translated to Sangam syntax (`of:=SUM([.B2:B2])` →
  `=SUM(B2:B2)`, one shared translator with the extractor), merged
  covered cells skipped, padding repeats advancing position only,
  filled cells past the sheet caps refused honestly like XLSX.
  Extensionless ODS downloads are sniffed by their mimetype member
  (previously any zip was fed to the XLSX importer). Import label:
  "Import CSV, Excel or ODS".
- **DOCX text boxes, endnotes, comments**: text boxes follow their
  anchor paragraph exactly once (the VML fallback twin is skipped),
  including boxes in tables and headers/footers; `word/endnotes.xml`
  and `word/comments.xml` are appended labelled, comments with author
  and date. Footnotes also fall back to the zip part when package
  relationships omit it.
- **XLSX uncached formulas**: a cheap sheet-XML scan detects formulas;
  only then does a second load fill empty formula cells with the
  formula itself. Cached values still win.

## Evidence

- New `tests/test_p20_office.py`: 16 passed (14 of the first 15
  failing-first; header/footer + deleted-text test added with the
  fix). One existing needle updated for the import label
  (`test_p10_sheet.py`).
- Neighbours: p20 + p19 + p13 + p14 office + p10 sheet + p11 office
  82 passed / 1 failed (the import-label needle, fixed and re-proven
  with p20: 17 passed). `test_document.py` + `test_p3_38_kb_sync.py`
  + `test_opt7_files_surfaces.py`: 143 passed / 8 failed, all 8 the
  RAG embedding environment artifact (httpx failure in
  `index_document` under parallel batches); the two representative
  failures re-proven passing with `--cached-embeddings`.
- Ruff: no new findings in touched Python (2 pre-existing findings in
  `spreadsheet.py` untouched); `git diff --check` clean; `node
  --check` clean on the four touched JS files. Frontend change is
  accept lists + label + icon rows only — first-load impact negligible
  (coordinator measures).

## Leftovers (honest)

- ODF export is not added: Sangam still exports DOCX/XLSX/PPTX/PDF;
  an imported ODS edits and exports as XLSX/CSV.
- ODT/ODP open as extracted text (Files/chat/knowledge), not as
  editable documents/slides — same as DOCX/PPTX uploads today.
- ODS import does not carry column widths, charts, freeze panes or
  filters (XLSX import carries widths/freeze/charts/filter).
- Formula translation covers reference syntax and argument
  separators; ODF-only functions import as formulas the engine will
  report as errors rather than silently dropping.
- Live legs unexercised as ever (real phone/providers/engines); ODF
  fixtures are hand-built to the spec shape, not saved by a real
  LibreOffice install.
