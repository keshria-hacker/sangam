# P26-OFFICE — highlight rules can be authored (2026-12-15)

Branch `phase26/office`, base `7a962790` (Phase 25 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency, no new
CSS: the panel reuses the toolbar/button/input classes and the
spreadsheet JS is lazy, so first-load is unchanged at
454,951 B gz (<455,000; 49 B headroom).

## Decision

The P25 leftover: imported highlight (conditional-formatting)
rules rendered, were named, could be removed and exported back,
but a user could not create or edit one. Authoring is offered for
the simple kinds in plain words, and deliberately not for the
rest:

- **Authorable**: number/date comparisons (equal, not equal,
  greater, at least, less, at most, between, outside), text
  contains / does not contain / begins with / ends with,
  duplicate values, values that appear once, top/bottom N or N%,
  above/below average (optionally including equal), 2–3 colour
  scales (low/middle/high), and data bars (bar colour, optional
  negative colour, show/hide the number). Styled kinds take a
  fill colour, text colour, bold and italic.
- **Not authorable, named honestly in the panel**: formula rules
  and icon sets from a file keep working, are listed, and can be
  deleted, but the simple editor cannot change them — flattening
  cell-relative formulas or icon thresholds into the plain form
  would lose detail silently. The same applies to an imported
  rule whose detail exceeds the form (a colour scale with custom
  stops, data bars with custom bounds/lengths/axis, an average
  with standard deviations, a cell-is bound that is an
  expression): its Edit button is disabled with the reason in
  its title, never a lossy edit.
- **Priority**: rules are checked top-down, first match wins per
  property (as before). A newly added rule goes to the top so it
  is not hidden behind an older rule on the same cells; editing
  keeps a rule's place. The panel says this in plain words.
- **Refusals are plain and specific**: bad range, a range over
  10,000 cells (the live-evaluation cap, so a rule is never
  created that the grid would silently not check), missing
  value/text, between with the larger value first, percent over
  100, no style chosen, and the 100-rule sheet cap (delete one
  first — never a silent drop).
- Text bounds in a number/date rule are stored quoted (Excel's
  spelling), numbers and real dates as themselves.

## What landed

- **Shared builder, both engines**: `conditional_rule_from_spec`
  (backend) and `buildConditionalRule` (JS core) read the same
  spec and return the stored rule or one plain error;
  `upsert/delete_conditional_rule` and their JS mirrors add
  (first), replace in place, and delete, with the cap refusing
  instead of dropping. `conditionalRuleSpec` turns a stored rule
  back into editor fields, or null when editing would lose
  detail. A JS-mirror agreement test pins parity.
- **Grid UI**: a Highlight rules button opens a panel under the
  toolbars — Cells (prefilled from the selection, with Use
  selected cells), the rule kind in plain words, only the fields
  that kind needs, Add rule / Save rule / Cancel edit, a plain
  message line, and the sheet's rules listed in order with
  Edit/Delete each. Rules colour cells live, print follows the
  grid, and the PDF export draws them (all through the existing
  evaluator). Undo undoes add/edit/delete; switching sheet or
  undoing cancels a pending edit so an index can never go stale.
  Read-only grids get the panel disabled. The status line and
  cell tooltips now describe cell-is/text/formula rules in words
  ("values greater than 90 highlighted on A1:A5", "text
  containing “paid” …") instead of "a highlight rule".
- **XLSX priority order**: import now sorts rules by Excel's
  priority attribute. The file groups rules by range, so
  document order alone reshuffled overlapping rules on a
  round-trip; authored order now survives export → import.
- **Second depth item — theme colours (P25 leftover)**:
  theme+tint conditional colours resolve on XLSX import against
  the file's own `xl/theme/theme1.xml` scheme (srgbClr and
  sysClr lastClr), with Excel's HSL-luminance tint rule. This
  covers rule fill/font, colour-scale stops and data-bar
  colours. A file with no theme part leaves theme colours
  unresolved rather than guessed from a default palette;
  indexed colours are still left out, named below.

## Evidence

- New `tests/test_p26_office.py`: 12 tests, 12 failing-first,
  12 passed. Covers every authorable kind, plain refusals,
  text quoting/dates, live styles + descriptions, create/edit/
  delete + priority + cap, XLSX+ODS round-trip of authored
  rules, PDF fill, theme resolution (including a recoloured
  custom theme in the file), JS-mirror parity, and UI pins
  (including no new CSS).
- Neighbours: P26+P25+P24+P23+P22+P21+P20+P19+P15+P14+P13+P12+
  P11 office + P10 sheet + first-load budget — 177 passed.
  Document + export/import cluster — 151 passed, 2
  embedding-environment failures that pass with
  `--cached-embeddings` (the known P24 artifact), 153/153
  effective. Final delta P26+P25+P24 — 38 passed.
- LibreOffice 24.2.7.2 headless, real conversions on a workbook
  with all 10 authored rules: Sangam XLSX → LibreOffice ODS →
  Sangam and Sangam ODS → LibreOffice XLSX → Sangam both keep
  every rule with its values, colours and thresholds. Known
  LibreOffice-side differences, already named in Sangam's export
  notes: the ODS leg regroups rule order by range and adds
  data-bar min/max lengths (10/90); the XLSX leg drops the
  data bar's negative colour. The ODS also converts to PDF
  cleanly. Theme check: LibreOffice's own conversion of the
  theme fixture resolves accent1 tint +0.4 to `#95b3d7` and the
  scale stops to `#c0504d`/`#fcd5b5` — exactly Sangam's values.
- Browser probe (Playwright/Chromium, desktop 1280 + phone
  390): 26/26 — panel opens with the selection range, add
  colours A5 live (computed `rgb(255, 199, 206)`), plain
  confirmation and refusal, edit loads and saves in place, icon
  rule Edit disabled with the honest title, colour scale adds,
  delete works, Undo restores, no sideways scroll, no page
  errors.
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff at base count (spreadsheet 1
  pre-existing, new test file clean); `git diff --check` clean;
  first-load 454,951 B gz, unchanged.

## Honest leftovers

- Formula and icon-set rules are still not authorable, and
  checking (data-validation) rules still cannot be authored in
  the UI — both imported kinds render, are enforced, can be
  removed and export back.
- Indexed (palette) colours in XLSX conditional styles still
  import without their colour; theme colours in a file with no
  theme part likewise. The rule and its other style parts
  survive.
- A validation rule's allow-blank=false still does not block
  clearing a cell, and merged-cell text still ellipsises (P24
  leftovers, unchanged).
- Rules over more than 10,000 cells still export but are not
  evaluated cell-by-cell; the editor refuses to create one and
  says why, but an imported whole-column rule still shows no
  live colour in the grid.
