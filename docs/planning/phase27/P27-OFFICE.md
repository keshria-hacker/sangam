# P27-OFFICE — formula/icon highlight rules and checking rules can be authored; indexed colours import (2026-12-15)

Branch `p27-office`, base `3f3b5b2d` (Phase 26 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency, no new
CSS: both panels reuse the toolbar/button/input classes and the
spreadsheet JS is lazy, so first-load is unchanged.

## Decision

The three Phase 26 leftovers are closed, none by flattening:

- **Formula highlight rules are authorable.** The form says the
  formula is written for the first cell of its range and other
  cells adjust (Excel's own convention), with the banded-rows
  example `=MOD(ROW(),2)=0`. The builder parses the formula and
  refuses plainly: empty, unreadable, over 500 characters, or a
  function Sangam's engine does not know — named, because such a
  rule would never light up (e.g. VLOOKUP). Stored without "=",
  as imported rules are.
- **Icon-set rules are authorable** for the 17 sets Excel,
  LibreOffice and Sangam's writer all carry (traffic lights,
  arrows, flags, signs, symbols, rating, quarters, red-to-black;
  3/4/5 icons), with percent/number/percentile thresholds typed
  smallest-first, reverse order and show/hide the number.
  Thresholds must be increasing and in range; refusals say why.
  An imported rule with formula/min/max thresholds, strict
  greater-than bounds, or a newer Excel set (3Stars/3Triangles/
  5Boxes) stays uneditable rather than flattened — it keeps
  working and can be deleted.
- **Checking (data-validation) rules are authorable** in their
  own panel: choose-from-a-list (typed choices one per line, or
  choices from cells on the same sheet), whole number, number,
  date, time, text length and formula-is-true, with operator and
  bounds (empty bound = any value of that type, except text
  length), "Empty cells are allowed", and the when-selected /
  when-wrong messages. A new checking rule goes to the end of
  the list so an older rule on the same cells keeps deciding
  (highlight rules still go first — colour priority); editing
  keeps a rule's place; the 100-rule cap refuses instead of
  dropping. Bounds that are expressions and choices on another
  sheet stay uneditable, named honestly.
- **"Cannot be left empty" is real now** (the P24/P26 leftover):
  `allow_blank: false` is stored explicitly (absent still means
  "never said", so older workbooks behave as before), blocks
  clearing a cell with a plain message, marks empty required
  cells in the grid, and survives XLSX/ODS both ways. Prompt/
  error titles ride through an edit even though the form shows
  only the messages.
- **Indexed XLSX colours import with their colour**: rule fill/
  font, colour-scale stops (which previously dropped the whole
  scale) and data-bar colours resolve against the file's own
  `<indexedColors>` palette when it recolours slots, else the
  standard Office palette, tint included; system slots 64/65
  are black/white. Verified identical to LibreOffice's own
  resolution, custom palette included.

## Adjacent gaps found by probing, fixed

- `ROW()`/`COLUMN()` (no argument = the cell being read or
  checked; with a reference = that reference) plus `ISBLANK`,
  `ISNUMBER`, `ISTEXT`, `ISERROR`, `SEARCH`, `FIND` in both
  engines — imported banded-row formula rules previously could
  never match. Rule evaluation now carries the checked cell as
  context in both engines.
- A newer Excel icon set (3Stars) crashed XLSX export outright;
  it now exports to ODS, is skipped in XLSX, and the export note
  names it.
- Overlapping checking rules silently lost all but the last on
  ODS export (an ODS cell names one rule); the export note now
  names the overlap and points at Excel. Excel carries all.
- "Any whole number/date/time" rules export to Excel with
  sentinel bounds no real value crosses (Excel needs bounds;
  boundless rules are mangled by LibreOffice to between 0 and
  0); Sangam recognises its sentinels on XLSX and ODS import
  and reads them back as no bounds.
- Icon shapes for stars/triangles/boxes/signs/symbols draw as
  themselves in grid/print instead of a plain circle; formula
  and icon rules describe themselves in words ("cells where
  MOD(ROW(),2)=0 is true highlighted…", "traffic-light icons…").

## What landed

- **Shared builders, both engines**: `conditional_rule_from_spec`
  gains formula/icon_set; new `validation_rule_from_spec`,
  `upsert/delete_validation_rule` and JS mirrors
  (`buildValidationRule`, `validationRuleSpec`,
  `upsert/deleteValidationRule`) read the same spec and return
  the stored rule or one plain error. `conditionalRuleSpec`
  now round-trips formula and plain icon rules. JS-mirror
  agreement tests pin parity.
- **Grid UI**: Highlight rules gains Formula-is-true and Icons
  kinds; a Checking rules button/panel mirrors it (Cells, Use
  selected cells, kind in plain words, only the fields that
  kind needs, Add/Save/Cancel, message line, ordered list with
  Edit/Delete). Undo undoes add/edit/delete; switching sheet or
  undoing cancels a pending edit; read-only grids get both
  panels disabled. Status line points at the Checking rules
  button; empty required cells are marked.
- **Import/export**: indexed palette parsing threaded through
  rule styles, scales and bars; explicit allow-blank both
  formats; sentinel-bound recognition; ODS overlap note; XLSX
  newer-icon note. Shape change for the coordinator: workbook
  JSON may now carry `"allow_blank": false` on a validation
  rule (absent/true unchanged); no routes/tables/settings move.

## Evidence

- New `tests/test_p27_office.py`: 16 tests, 15 failing-first
  (the overlap-note test was added with its fix), all passed.
  Covers both builders and every refusal, live styles and
  enforcement (including cannot-be-empty), create/edit/delete
  and caps, indexed import (standard/custom palette, tint,
  system slots, scale/bar), XLSX+ODS round-trip of authored
  rules, newer-icon honesty, ODS overlap note, new functions,
  JS-mirror parity, UI pins (including no new CSS). Three P26
  pins that asserted formula/icon rules were not authorable
  were updated to the expanded behaviour.
- Neighbours: P27+P26+P25+P24+P23+P22+P21+P20+P19+P15+P14+P13+
  P12+P11 office + P10 sheet — 187 passed. Document tests
  129 passed; export/import cluster + frontend-perf 39 passed
  with 1 embedding-environment failure that passes standalone
  with `--cached-embeddings` (the known artifact), 40/40
  effective. (One cluster run hit /dev/shm exhaustion from
  parallel scratch copies and was re-run in pieces.)
- LibreOffice 24.2.7.2 headless, real conversions: authored
  workbook (2 formula rules, icon set, all 9 checking-rule
  shapes) Sangam XLSX → LibreOffice ODS → Sangam and Sangam
  ODS → LibreOffice XLSX → Sangam keep every rule, values,
  thresholds, choices-from-cells and cannot-be-empty; the ODS
  also converts to PDF cleanly. All 17 authorable icon sets
  survive LibreOffice both ways. Indexed fixture: Sangam's
  resolution equals LibreOffice's exactly (#ff0000/#0000ff
  fill/font, scale #ff0000→#00ff00, bar #0000ff, tinted
  #ff6666, system #000000), custom palette #123456 honoured.
  Known LibreOffice-side limits: it drops a boundless
  ("any whole number") checking rule on the ODS→XLSX leg and
  writes sentinel bounds on the XLSX→ODS leg (Sangam reads
  those back as no bounds).
- Browser probe (Playwright/Chromium, desktop 1280 + phone
  390): 24/24 — formula rule bands rows live (computed
  background on even rows only), icon rule draws 5 icons,
  unknown function refused by name, checking list rule adds/
  edits/deletes, cannot-be-empty named in the list, saved
  workbook carries both rule kinds, Undo restores, no
  sideways scroll, no page errors.
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff tests/ clean, spreadsheet.py at its
  1 pre-existing error; `git diff --check` clean.

## Honest leftovers

- Choices from cells on another sheet and expression bounds
  still cannot be authored/edited (imported ones keep working;
  choices-from-cells reads the same sheet only, as before).
- Newer Excel icon sets (3Stars/3Triangles/5Boxes) render and
  export to ODS but cannot be authored and are named, not
  carried, in XLSX export.
- SEARCH does not implement Excel's `*`/`?` wildcards (plain
  substring, case-insensitive); FIND is exact. A rule formula
  over 500 characters or using an unknown function is refused
  at authoring; imported ones keep their stored form and
  simply never match.
- Rules over more than 10,000 cells still export but are not
  evaluated cell-by-cell; both editors refuse to create one
  and say why. Merged-cell text still ellipsises (P24).
- LibreOffice drops boundless checking rules on ODS→XLSX (its
  limit, recorded above); Sangam-to-Sangam round-trips keep
  them in both formats.
