# P28-OFFICE — cross-sheet choices, expression bounds, newer icon sets (2026-12-15)

Branch `p28-office`, base `0243ff00` (Phase 27 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency, no new
CSS: panels reuse the toolbar/button/input classes and the
spreadsheet JS is lazy, so first-load is unchanged.

## Decision

The three Phase 27 leftovers are closed, none by flattening:

- **Choices from cells on another sheet are authorable and
  live.** The checking panel accepts `Lists!A1:A5` or
  `'My Lists'!A1:A5` (unknown sheet names refused by name when
  the form knows the sheets; naming this sheet stores the plain
  same-sheet form). Stored canonically as
  `'My Lists'!$A$1:$A$4`. The picker and the check read the
  named sheet — before this batch the sheet prefix was stripped
  and the same cells on the *wrong* sheet decided, so a valid
  choice was refused and a wrong-sheet value passed. Formula
  choice cells contribute their result, as Excel's dropdown
  shows it. A source sheet that cannot be found yields no
  choices, so the rule never blocks on a guess. Imported
  mangled spellings (`My Lists!$A$1:My Lists!$A$3` from older
  Sangam ODS exports, unquoted names from LibreOffice)
  canonicalise on load.
- **Expression bounds are authorable and enforced.** A bound
  typed with `=` (`=$B$1`, `=TODAY()`, `=SUM($B$1:$B$2)`) works
  in checking rules (whole/decimal/date/time/text-length,
  mixed literal/expression between-bounds included), cell-is
  highlight rules, and icon thresholds (thresholds measured by
  "formulas, separated by semicolons", since a formula may
  contain commas). Stored without `=`, as imported rules are;
  relative references move with the checked cell; cross-sheet
  references resolve against the workbook. Unknown functions
  are refused by name at authoring. Imported bounds Sangam
  cannot read never block typing (a date rule with a
  `VLOOKUP` bound previously blocked every real date).
  `TIME()` and `NOW()` joined both formula engines so time and
  date bounds can name them.
- **Newer icon sets author and round-trip.** Stars (3),
  Triangles (3) and Boxes (5) join the icon list. In XLSX they
  travel as Excel's x14 conditional-formatting extension — the
  spelling LibreOffice writes — written by finishing the sheet
  XML after openpyxl's save (standard rules renumbered so
  authored priority interleaves exactly), and read back on
  import (openpyxl drops the extension; Sangam previously lost
  these rules importing a LibreOffice/Excel file). ODS carries
  them as calcext, as before. The old "newer icon set not in
  this Excel file" note is gone; only a set Sangam does not
  know at all is named.

## Adjacent gaps found by probing, fixed

- **Stop-if-true** highlight rules were dropped on import:
  stored as `stop_if_true`, enforced in both engines (a
  matching rule ends checking for that cell, graded rules
  included), authorable ("Stop checking lower rules when this
  matches"), round-trips XLSX. ODS has no spelling LibreOffice
  keeps (verified live both directions), so the ODS export
  note names the stop it cannot carry.
- **Warn-but-allow checking rules** (`errorStyle` warning /
  information) were imported as stop rules and blocked values
  Excel would save: stored as `error_style`, authorable ("When
  a value breaks it: Stop it / Warn but allow / Just tell me"),
  the value saves and the warning shows in the status line
  (surviving the Enter-move), round-trips XLSX `errorStyle`
  and ODS `table:message-type`. A style whose message is
  switched off in the file is not stored as a warning.
- **LibreOffice ODS bound spellings imported untranslated**:
  `[.$B$1]`, `SUM([.$B$1:.$B$2])`, `DATE(2026;1;31)` and
  `TIME(17;0;0)` in checking and cell-is rules now translate
  to the stored Excel spelling (DATE/TIME literals become
  plain bounds). Sangam's ODS export writes those spellings
  (literal date/time bounds as DATE()/TIME() calls instead of
  bare `2026-01-31` arithmetic, cross-sheet lists in
  LibreOffice's `[$'My Lists'.$A$1:.$A$4]` bracket shape).
- Highlight/checking evaluation and PDF print now receive the
  workbook, so expression bounds and formula thresholds can
  read other sheets everywhere the grid can.

## What landed

- **Shared builders, both engines**: `validation_rule_from_spec`
  / `buildValidationRule` gain cross-sheet sources (spec
  `sheetName`/`sheetNames`), expression bounds and
  `errorStyle`; `conditional_rule_from_spec` /
  `buildConditionalRule` gain expression cell-is bounds,
  formula icon thresholds and `stopIfTrue`.
  `validationRuleSpec` / `conditionalRuleSpec` round-trip all
  of it (expression bounds shown with `=`; bounds whose
  functions Sangam does not know stay uneditable).
  `validation_check` / `validationCheck` and
  `conditional_styles` / `conditionalStyles` take an optional
  workbook; new `validation_warning` / `validationWarning`.
  JS-mirror agreement tests pin parity.
- **Grid UI**: Stars/Triangles/Boxes options, formula
  thresholds, stop checkbox, cross-sheet source hint,
  warn-but-allow select, plain hints for `=` bounds; picker,
  invalid scan, paste/fill checks and print all pass the
  workbook. Undo/read-only behaviour unchanged.
- **Import/export**: x14 icon writer/reader, errorStyle and
  stopIfTrue both formats (ODS stop named), ODS bound
  translation both ways, canonical list sources. Shape change
  for the coordinator: workbook JSON may now carry
  `"error_style"` on a checking rule, `"stop_if_true"` on a
  highlight rule, and canonical cross-sheet list sources;
  absent keys behave exactly as before. No routes/tables/
  settings move.

## Evidence

- New `tests/test_p28_office.py`: 12 tests, all failing-first,
  all passed. Covers cross-sheet author/check/options and
  refusals, canonicalisation, expression bounds for every
  checking kind plus relative shift, unreadable-bound honesty,
  cell-is/icon-formula/stars authoring and live styles, x14
  XLSX round-trip with interleaved priority, stop-if-true and
  warning live + XLSX/ODS round-trip + ODS stop note, ODS
  spellings both ways, TIME/NOW, JS-mirror parity, UI pins
  (including no new CSS). Four P27 pins that asserted the old
  leftovers and one P25 pin (formula choice cells) updated to
  the expanded behaviour.
- Neighbours: P28+P27+P26+P25+P24+P23+P22+P21+P20+P19+P15+
  P14+P13+P12+P11 office + P10 sheet + P25 perf — 207 passed.
  Document + export/import cluster + perf: 159 passed with 2
  embedding-environment failures that pass standalone with
  `--cached-embeddings` (the known artifact), 161/161
  effective.
- LibreOffice 24.2.7.2 headless, real conversions: authored
  workbook (cross-sheet list, expression/date/time/warning
  checking rules, stop-if-true, 3Stars + 5Boxes) Sangam XLSX →
  LibreOffice ODS → Sangam and Sangam ODS → LibreOffice XLSX →
  Sangam keep every rule, bound, choice source and warning
  style; LibreOffice reads Sangam's x14 (stars/boxes survive
  its conversion) and writes x14 back (Sangam reads it).
  3Triangles with formula thresholds likewise both ways; the
  XLSX also converts to PDF cleanly. Known LibreOffice-side
  limit: it drops stop-if-true in both directions (Sangam
  XLSX carries it; the ODS note names it).
- Browser probe (Playwright/Chromium, desktop 1280 + phone
  390): 12/12 — cross-sheet rule adds from the panel, picker
  shows the other sheet's choices, non-choice refused plainly,
  choice saves, warn-but-allow saves with the warning shown,
  expression bound enforced, stars + formula thresholds + stop
  add and draw, edit shows the formula thresholds back, no
  sideways scroll, no page errors.
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff tests/ clean, spreadsheet.py at its
  1 pre-existing error; `git diff --check` clean.

## Honest leftovers

- Colour-scale stops and data-bar bounds with custom
  (formula/number/percent) values still cannot be authored or
  edited — imported ones keep working and evaluate live;
  icon thresholds were the expression-bound gap closed here.
  Mixed-type or strict-greater-than (`gte: false`) icon
  thresholds likewise stay uneditable.
- Custom per-icon images in an x14 icon set, and data-bar
  negative colour/axis in the x14 extension, are not read on
  XLSX import (the rules' thresholds/colours still import via
  ODS; the XLSX export note still names negative bars).
- Stop-if-true cannot ride ODS (LibreOffice drops it both
  ways); the export note names it and Excel keeps it.
- Grouped (outline) rows/columns still import as hidden rows
  only — the group structure itself is not carried. Merged-
  cell text still ellipsises (P24). Rules over more than
  10,000 cells still export but are not evaluated
  cell-by-cell; both editors refuse to create one.
