# P19-OFFICE — office import fidelity (Phase 19)

Branch `phase19/office`, base `cf2ca44a`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge,
no white-box/black-box. No route/table/Alembic/frontend change, so
first-load is untouched. All no-AI, local, weak-laptop safe: the same
bounded extractors, no new dependency.

## Audit (data-filled files, before)

Probed with real files a person uploads (Word report with a table
between paragraphs, deck with table + notes, Excel-locale CSV, tall
sheet, Sangam's own exported PDF/DOCX brought back in). Genuine unseen
gaps in `backend/document.py` — the one extractor behind chat
attachments, Files, artifacts and knowledge sync:

1. **DOCX**: every table was moved to the end of the document and
   flattened one cell per line; merged cells repeated; headers,
   footers and real Word footnotes (which Sangam's own DOCX export
   writes, P14) were dropped on the way back in.
2. **PPTX**: table, grouped and chart shapes were skipped entirely (a
   prices slide came in as only its title); speaker notes (which
   Sangam's own PPTX export writes) were dropped.
3. **CSV**: semicolon/tab/pipe files came in as one mangled column,
   cp1252/latin-1 files failed with a decode error, codes like
   `00123` were coerced to `123`, a name `NA` was swallowed as
   missing, >200 rows truncated silently, and `.tsv` extracted to
   empty text.
4. **XLSX**: every row was padded to 256 columns (~250 empty fields
   of RAG pollution per row), blank rows kept, >200 rows truncated
   silently.
5. **PDF**: aligned table columns came in as space-joined lines, so
   which value belonged to which heading was guesswork (the Phase 18
   leftover "PDF tables not reconstructed").

Already-verified work was not repeated: sheet CSV/XLSX import
(sniffing, caps), slide table blocks + notes export, poster/design,
voice and human-code save/run safety were audited and left alone.

## Landed (failing-first: 11 of 13 new tests failed before)

- Tables keep row structure as Markdown (`_md_table`) wherever the
  source has rows.
- DOCX body in document order (paragraph/table interleaved), merged
  cells once, nested-table text kept, headers/footers once (linked
  sections not repeated), footnotes appended as a numbered Notes list.
- PPTX recurses into groups, renders table + chart data as Markdown
  rows, appends `Speaker notes: …` labelled as notes.
- CSV/TSV: delimiter + encoding sniffed from a bounded head
  (`,` `;` tab `|`; utf-8-sig with cp1252 fallback), values kept as
  written (`dtype=str`, `NA` kept), honest notes past 200 rows /
  256 columns.
- XLSX: real sheet width only, trailing empties trimmed, blank rows
  dropped, honest note past 200 rows (existing sheet/column notes
  kept).
- PDF: aligned tables reconstructed only on strong evidence (≥3
  consecutive lines, same short-cell count, column starts within
  6 chars) — prose is never turned into a table (pinned by test).

Mocked-shape neighbours keep working: identity/type guards keep
MagicMock documents on the old paths, and the patchable lazy-import
surface (OPT-3) is unchanged.

## Evidence

- New `tests/test_p19_office.py`: 14 passed (11 failing-first; the
  chart test added with the fix).
- Neighbours: `test_document.py` 101 passed (28 OCR/51 MB-fixture
  tests deselected — parallel batches filled `/dev/shm` and those
  writes hit ENOSPC, an environment artifact, not a code failure;
  the same tests' non-OCR neighbours all pass), `test_p13_office.py`
  + `test_p14_office.py` 25 passed, extraction slice of
  `test_p12_stress.py` + new file 19 passed.
- Ruff clean on touched files; `git diff --check` clean.
- No frontend file touched: first-load budget unchanged.

## Leftovers (honest)

- PDF tables whose cells pypdf emits with single spaces (some
  positioned-cell exports) are not reconstructed — only the aligned
  multi-space form; two-column prose with aligned short lines could
  in principle read as a table.
- DOCX text boxes, endnotes and comments are still not extracted.
- XLSX formula cells with no cached value still read as empty
  (data-only load); ODT/ODS/ODP are still not accepted uploads.
- Live legs unexercised as ever (real phone/providers/engines).
