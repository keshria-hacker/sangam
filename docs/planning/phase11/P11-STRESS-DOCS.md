# P11-STRESS-DOCS — stress/edge + docs accuracy (Phase 11)

Branch `p11/stress`, base `3dd8df8e` (wave-1 batches merged).
Counts unchanged: 729/4/0. No push, language held, flagged untouched.
RESUME/CODEX/CHANGELOG untouched (coordinator consolidates — list at
the end).

## Method

Failing-first: `tests/test_p11_stress_docs.py` (24 tests) written
before the fixes; 19/19 runnable cases failed on base, the other 5
were proven by timed probes instead of running them pre-fix (they
hang or allocate gigabytes on base: narrow-box long-word render
>55 s, extreme-aspect cover 27 s, 100k-bracket markdown cleaning
quadratic at 20k = 2.4 s, tall nowrap text overlay geometry
24000×24000 = 576 MP, 12000×12000 source decode). All 24 pass after.

## Findings fixed

### P1 — hangs / memory / data corruption / injection

- **Poster long word in a narrow box hung export** (`_measured_lines`
  re-measured O(n²) prefixes stepping down one character at a time).
  Now binary-searches the longest fitting prefix.
- **Poster nowrap/italic text overlay escaped the pixel budget**: the
  budget counted the layer box, not the symmetrically padded overlay
  (a 4×8000 nowrap layer at 3× would allocate ~576 MP). The padded
  overlay is now budgeted before allocation, with an honest refusal;
  lines below the overlay are no longer drawn.
- **Poster extreme-aspect image cover** built an intermediate hundreds
  of times the target (1×4000 into a square: 27 s). Cover now crops
  to the target aspect first, then resizes.
- **Poster source-image decompression bomb**: declared pixels are
  checked from the header before decode (64 MP cap; an 8000×6000
  phone photo still fits), refused honestly.
- **Sheet sort rewrote other-sheet references**: `=Other!A2` on the
  sorted sheet became `=Other!A3` after sorting (the qualifier matched
  separately, leaving the ref bare) — silent data corruption, in both
  the Python engine and the JS mirror. The qualifier is now part of
  the reference; only bare refs and refs qualified with the sorted
  sheet's own name follow moved cells.
- **Sparse-sheet export amplification**: one filled cell at GR5000
  turned a tiny workbook into a 9 MB HTML / ~62 MB PDF / million-cell
  CSV. Rectangle exports (CSV/HTML/PDF/Word/text/Markdown, plus the
  browser print view) now refuse honestly past 250,000 rectangle
  cells and point at Excel; XLSX stays sparse-native and uncapped.
- **CSV/Excel formula injection**: computed text starting with `=`
  (or blanks then `= + - @`) was exported raw and would execute in
  other spreadsheet apps; document-table cells starting `=`/`+`
  became real Excel formulas. All guarded with the apostrophe prefix.
- **Markdown cleaning was quadratic** on bracket-heavy text
  (`[`×100k in a document export). Link stripping is now linear
  (indexed closing brackets); emphasis/code spans are length-bounded.
- **Slide PDF images were broken**: `_slide_draw` shadowed the
  caller's XObject list, so pages drew `/ImN` names missing from the
  page resources (handout slide 2+ reused slide 1's image name).
  Images now register correctly in slide PDF and handout.

### P2 — honest errors instead of 500s / silent loss

- Poster layout shortcut: non-string layout/preset, string width,
  half a size (`width` without `height` was silently ignored),
  non-dict `texts` — all honest `PosterDesignError`s now. Huge JSON
  integers (10^400) in poster/slide geometry no longer OverflowError.
  Export scale rejects bool/float.
- Sheet huge-integer cells (400 digits, valid data) crashed chart
  data, sort and currency/percent formatting with OverflowError.
  Charts drop unplottable values, sort compares via Decimal,
  formatting falls back to plain text.
- Sort descending reversed equal-key rows; now stable in both
  directions (blanks last either way), Python + JS.
- XLSX import: >20 sheets and filled cells beyond row/column caps
  were silently dropped — now honest refusals (CSV-import philosophy);
  absurd column widths (1e308) crashed — clamped; one malformed chart
  can no longer sink the whole import (per-chart guard).
- XML-illegal control characters crashed Word/Excel/PowerPoint
  exports (cells, chart titles, deck text/notes, document titles);
  they are stripped at export (`xml_safe`), and poster SVG / chart
  SVG strip them too. Excel sheet titles from document titles are
  sanitised (`Bad/Title: [x]` no longer crashes).
- Handout speaker notes past three lines were silently cut; now
  ellipsised with an honest export note.
- Deck→Markdown: alt text could inject links/images and multi-line
  notes could inject slide separators/headings; alt is flattened and
  every notes line is quoted.
- Palette search abuse: query capped (80 chars / 8 terms, input
  `maxlength`), empty-state echo truncated, tampered/oversized
  recently-used storage deduped and capped.
- Artwork tampering verified: poster artwork ids are allow-listed
  (traversal refused, `artwork_bytes` returns None), settings
  background is manifest-gated in the applier, slide/poster artwork
  pickers only offer manifest ids. Pinned by test.
- JPG flatten verified correct (half-red over transparency →
  pink on paper white, not black) and pinned.

Credential scrub: no new surface echoes credentials; catalogue,
poster SVG and exports carry no keys/paths (existing bundle scrub
untouched).

## Docs accuracy (ARCHITECTURE + README + feature docs)

- ARCHITECTURE: poster route/module rows now PNG/JPG 1x/2x/3x in the
  vendored fonts; workflows catalog row describes the 45-entry
  grouped searchable palette with keywords; spreadsheet section notes
  the P11 freeze/charts model; new Phase 11 wave-1 bullet (artwork
  19 images / 64 variants, poster depth, office depth, palette, this
  stress batch).
- README: Create row (templates, charts/sort/filter, handout,
  PNG/JPG/SVG), Workflows row (grouped searchable palette), welcome
  paragraph (named devotional set, 64 variants, lazy), poster-font
  leftover replaced with the real latin-subset limit, Phase 10
  complete + Phase 11 wave 1 landing, saved-artifact download row
  (handout, PNG/JPG/SVG).
- `docs/ALL_IN_ONE_COVERAGE.md` Phase 10 addendum updated to the
  wave-1 shape (charts/templates/handout/fonts/artwork/palette);
  the built-in-font leftover removed. No other feature doc mentions
  these surfaces.

## Evidence

- `tests/test_p11_stress_docs.py`: **24 passed** (isolated runner,
  cached embeddings, `/dev/shm/p11-stress`).
- Neighbours: p11 artwork/office/palette/poster + p10 poster/sheet/
  slides/stress + p9 exist → **105 passed**. Docs-drift + p11 set +
  new file → **60 passed**.
- `node --check` clean on the three touched JS modules; JS sort
  behaviour pinned through node in the test file.
- Ruff: poster clean, spreadsheet back to its 3 pre-existing,
  document_export 60 → 45 (noqa on lazy imports), slide_deck 4
  pre-existing, new test file clean.

## Honest leftovers

- Rectangle-export cap (250k cells) also refuses a legitimately huge
  dense sheet's CSV/PDF; Excel remains the escape hatch and the
  message says so.
- XLSX import now refuses files with >20 sheets or filled cells past
  the caps instead of importing a subset — deliberate (no silent
  loss), but a behaviour change worth a changelog line.
- Control characters are dropped silently at export (invisible in
  the editor; keeping them would corrupt the file).
- No browser probe in this batch (targeted-only); palette/print JS
  changes are syntax-checked and statically pinned, sort JS is
  node-executed. Milestone sweep should click palette search with a
  long paste and sheet print once.

## Coordinator updates needed (RESUME / CODEX / CHANGELOG)

- RESUME: Phase 11 wave-1 + P11-STRESS-DOCS landed on `p11/stress`;
  artwork 49 → 64 variants (19 images); poster PNG/JPG 1x/2x/3x
  vendored fonts (built-in-font leftover closed); office
  charts/freeze/sort/filter/print/templates + handout; palette
  grouped/searchable (45 entries); stress bounds above (250k
  rectangle-export cap, 64 MP poster source cap, sort qualifier fix,
  XLSX import honest refusals). Counts 729/4/0.
- CODEX_PROGRESS: batch entry with the P1/P2 list and evidence
  (24 new tests, 105 + 60 neighbour runs).
- CHANGELOG: user-facing lines — poster JPG/3x/real fonts/layouts,
  sheet charts/sort/filter/templates, slide handout/layouts/artwork,
  document templates, grouped searchable automation palette, more
  devotional artwork; behaviour changes: XLSX import refusals,
  sparse-sheet rectangle-export cap.
- ARCHITECTURE shape numbers (routes/tables unchanged by wave 1;
  test-file count moves with the new test files) — coordinator's
  measured recount at merge.
