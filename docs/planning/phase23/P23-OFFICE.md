# P23-OFFICE — imported sheets keep what they say (2026-12-14)

Branch `phase23/office`, base `cfbe1150` (Phase 22 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box.

## Gaps found by probing unseen states

- A UTF-16 CSV (Excel's "Unicode text" save) imported as
  NUL-filled garbage; cp1252 smart quotes/dashes/€ became control
  characters; pipe-delimited files came in as one column. Document
  extraction already decoded cp1252/pipe (P19) — sheet import had
  lagged behind; both now also read UTF-16.
- An Excel/ODS date-time lost its time on import (`15:30` vanished,
  only the date stayed); an ODS time-of-day cell fell back to
  display text.
- Cell links and comments vanished on XLSX/ODS import, and a
  hidden sheet came back visible on export — silently.
- A code like `00123` (PIN, account, phone fragment) was silently
  renumbered to `123` in the grid and in CSV/XLSX/ODS exports.
- Text starting with `+`/`@`/`-` gained a visible apostrophe in
  the Excel export, which then came back on re-import.
- CSV export of a multi-sheet/linked/noted workbook dropped the
  rest without saying so.

## What landed

- **Model (additive, optional)**: a cell may carry `link`
  (http/https/mailto only, bounded — a script/file link from an
  imported file is dropped, never stored) and `note` (bounded);
  a sheet may carry `hidden: true`. Both engines (Python + the JS
  mirror) preserve them through normalize/edit/paste/fill/
  structural edits; the grid shows a note dot + link/note tooltip
  and labels a hidden sheet's tab `(hidden)` so it is never a
  trap. No new route/tool/table/Alembic.
- **XLSX**: import keeps date-times, hyperlinks, comments
  (including note-only cells) and hidden sheets; export restores
  all four, writes date-times as real Excel date-times, and uses
  Excel's own `quotePrefix` text mark instead of a literal
  apostrophe. An all-hidden workbook exports its first sheet
  visible (Excel requires one).
- **ODS**: import reads `text:a` links, `office:annotation`
  notes (never leaking into cell text), date-time and time
  values, and hidden tables (`table:display="false"`); export
  writes the same shapes. Verified against real LibreOffice:
  Sangam ODS → LibreOffice XLSX → Sangam keeps the date-time,
  link, note and hidden sheet.
- **Codes stay codes**: a leading zero (`00123`, `-007`, `00.50`)
  is text exactly as written in both engines; aggregates and
  charts still read it as a number, so existing totals do not
  change. `0.5` and `0` stay numbers.
- **CSV**: UTF-16 (LE/BE BOM), cp1252 fallback and pipe
  delimiters on import; the export note now labels what CSV
  cannot carry (other sheets, links, notes) and points at
  Excel/ODS.

## Evidence

- New `tests/test_p23_office.py`: 10 tests, 8 failing-first
  (1 ODS date-time guard already passed via the text fallback;
  the CSV-note test was added with its fix), 10 passed.
- Neighbours: P22+P21+P20+P19+P15+P14+P13+P12+P11 office +
  P10 sheet + document + export/import cluster — 283 passed,
  2 embedding-environment failures that pass standalone with
  `--cached-embeddings` (2 passed). First-load budget test
  passed (spreadsheet JS is lazy, 0 first-load bytes).
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff no new findings (1 pre-existing in
  spreadsheet.py at base, was 2 — `_literal` now carries its
  noqa); `git diff --check` clean.

## Honest leftovers

- Merged cells, hidden rows/columns, data validation and
  conditional formatting still do not survive XLSX/ODS import
  (values do; layout/rules do not) — not labelled to the user
  yet, next office batch candidate.
- A cell link is shown in the grid tooltip but is not clickable
  in the grid (editing surface); it round-trips through
  XLSX/ODS. CSV/HTML/text exports carry the label only (CSV now
  says so).
- Comment author is not preserved (exports sign "Sangam");
  threaded Excel comments import as their plain text if openpyxl
  surfaces them, otherwise not at all.
