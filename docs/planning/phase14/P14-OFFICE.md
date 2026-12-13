# P14-OFFICE — Slides table block + picture crop + document footnotes

Base `0f97c889` (Phase 13 complete), branch `p14-office`. Counts stay
729 / 4 / 0. No AI needed anywhere; language held; flagged decisions
untouched. Scope decision (delegated, recorded here): close three of
the four recorded office leftovers — slides table block, slides
picture crop, document footnotes. **Track-changes-lite deferred
honestly**: a real one needs a suggestion/diff model, accept/reject
UI, and Word `w:ins`/`w:del` round-trip; a half version would risk
corrupting documents, and version history already covers "what
changed". It stays a named leftover rather than sprawling this batch.

## Decisions
- **Table block** is a fourth deck block kind (`kind:"table"`,
  `rows` of cells, `header` flag, `size`), capped 12 rows x 8
  columns x 200 chars/cell; ragged rows pad to one rectangle,
  agent numbers become text, oversize refuses plainly. Editor:
  Add table, double-click to type (one row per line, cells split by
  `|` — plain language, no grid-widget sprawl), Add/Remove row and
  column, Smaller/Bigger text. Layout changes now keep tables with
  pictures (user content, not decoration).
- **Picture crop** is `crop:{l,t,r,b}` fractions cut off each edge,
  clamped so a visible slice always remains; all-zero crop is
  omitted so old decks keep their exact shape. Editor sliders
  (Left/Right/Top/Bottom, max 60% each, opposite edges never meet)
  + "Show whole picture". Cropped region fills the block, matching
  PowerPoint/PDF export semantics exactly.
- **Footnotes** mirror the preview renderer
  (`shared/markdown.js parseWithFootnotes`) exactly: first
  definition wins, numbered by first reference, undefined reference
  stays literal, unreferenced definition dropped, code fences
  untouched, indented continuation lines join the note. Exports:
  Word gets **real footnotes** (footnotes part + references),
  HTML linked superscripts + Notes section with backlinks,
  PDF/text `[n]` + Notes list, Markdown slides PowerPoint `[n]` +
  a Notes slide, Markdown export keeps native `[^label]` syntax
  (round-trip). Sheet/CSV/Excel and raw-HTML artifacts untouched.
- Deck Markdown form carries tables as Markdown tables (`\|`
  escaped); Markdown decks with tables open as real table blocks,
  so deck -> Markdown -> deck keeps the table a table. Slides ->
  Word keeps tables as Word tables (was flattened "a · b" bullets).

## What landed
- `backend/slide_deck.py`: table block validation/normalisation,
  crop clamping, table <-> Markdown both ways.
- `backend/document_export.py`: footnote extraction + per-format
  writers (real Word footnotes part), native PowerPoint table +
  native picture crop, PDF/handout table grid (header tint, borders,
  truncated cells) and cropped-picture clip+scale, table rows
  respect `\|` escapes everywhere.
- `frontend slide_editor.js` + CSS: Add table, table rendering
  (header row, theme ink), row/column tools, double-click typing,
  crop sliders + reset; present/thumbnail rendering shared.
- Agent parity: `create_artifact` description documents table
  blocks, crop, and footnote syntax; validators are the shared
  deck parser.

## Evidence
- `tests/test_p14_office.py`: 10 tests, failing-first (10/10 failed
  before implementation) — table parse/ragged/caps, Markdown
  round-trip with pipe cells, native PPTX table + PDF/handout/
  Word table, crop clamp/omit, native PPTX crop values + PDF clip,
  real Word footnotes (part present, reference count, numbering by
  first reference, undefined literal, unreferenced dropped),
  HTML/PDF/TXT/MD footnotes, code-fence safety + multiline notes,
  slides-Markdown PPTX notes slide, frontend surface.
- Targeted + export cluster: **34 passed**. Neighbours (p10 slides,
  p11/p12/p13 office, document, document capability): **194 passed**
  + 3 `/dev/shm` disk-full failures (51 MB OCR fixtures, parallel
  batches) re-run standalone green; export/import cluster likewise
  14 disk-full failures then **24/24 green** standalone. No genuine
  failures.
- Frontend modules **155/155 parse + link**; design-slop **0 FAIL /
  1 WARN** (SLOP-07 deliberate); ruff: new test file clean,
  `slide_deck.py` 4 = base 4, `document_export.py` 44 < base 45.
- Browser visual check not run (no live browser in subagent); UI
  verified by surface tests and syntax checks.

## Honest leftovers / deferred
- Track-changes-lite deferred (see decision above).
- Table cells are plain text (no bold/colour per cell, no merged
  cells, no column widths); PDF table cells truncate with "..."
  instead of wrapping; crop is edge fractions only (no freeform
  drag-crop handles, no rotate).
- Footnotes: PDF/text notes collect at the end (not page-bottom);
  deck text-block footnotes stay literal in positioned PPTX/PDF
  (Markdown-form exports number them); footnote text is plain
  (inline Markdown cleaned, like other export text).
