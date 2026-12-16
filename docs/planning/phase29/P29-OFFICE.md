# P29-OFFICE — colour-scale and data-bar custom bounds (2026-12-15)

Branch `p29-office`, base `c4fb1830` (Phase 28 complete).
Counts 729/4/0 unchanged; i18n held; flagged decisions untouched;
local only, no push/packaging/white-box. No new dependency, no new
CSS: the panel reuses the toolbar/button/input classes and the
spreadsheet JS is lazy, so first-load is unchanged.

## Decision

The Phase 28 leftover is closed, not by flattening:

- **Colour-scale stops are authorable and editable in plain
  words.** Low, middle (2- or 3-colour) and high each choose how
  they are measured — lowest value, highest value, a number,
  percent of the span, percentile, or a formula typed with `=`
  (`=$D$2/2`). Imported custom stops (any mix of kinds) open in
  the form and rebuild to themselves; a bound whose formula
  Sangam cannot read, or a strict-greater (`gte: false`) bound,
  stays uneditable rather than guessed. Percent/percentile run
  0–100, same-kind numeric bounds must be increasing, unknown
  functions are refused by name — each refusal names the end
  ("low end", "middle", "high end"). A spec without bound fields
  keeps the old meaning exactly (lowest / 50th percentile /
  highest), so older workbooks and callers are unchanged.
- **Data-bar bounds likewise**: shortest/longest bar measured
  the same six ways, with the same validation. The rule list and
  status line now say the bounds in plain words ("a colour scale
  from 0 to 90% of the span", "data bars from =$D$1-50 to the 95
  percentile").

## Adjacent gaps found by probing, fixed

- **Data-bar negative colour and axis now round-trip XLSX.**
  They were dropped on export (named in the note) and never read
  on import. They ride Excel's x14 extension — the spelling
  LibreOffice writes: the standard dataBar rule stays as the
  fallback, its extLst id points at the x14 rule carrying
  negative colour, axis position/colour and fading. The reader
  overlays that detail onto the standard rule (matched by range
  and bounds); a bar with no standard twin still imports when it
  names its colour. The old export note is gone.
- **Solid vs fading (gradient) bars** are authorable ("Bar fill:
  Solid / Fading (gradient)"), stored as `"gradient": true`
  (absent is the solid bar Sangam has always drawn), drawn fading
  in the grid and as lightening strips in PDF print, and carried
  in XLSX x14 (`gradient="0"` for solid, so Excel shows what
  Sangam shows). ODS has no fading spelling: the ODS export note
  names it and the bar writes solid there.
- **Axis and bar lengths are authorable and drawn.** "Bars
  start: automatically (middle line below zero) / from a middle
  line / from the left", middle-line colour, shortest/longest
  length percent — all previously made a rule uneditable and
  were ignored when drawing. Drawing now honours them: a middle
  axis grows positive bars from the centre (they used to grow
  from the left edge), no axis named grows from the left even
  when the span crosses zero (the negative colour still marks
  negative values), lengths scale the bar, and the middle line
  draws in its colour in grid and PDF.

## What landed

- **Shared builders, both engines**: `conditional_rule_from_spec`
  / `buildConditionalRule` gain bound fields (`lowType`/
  `lowValue`, `midType`/`midValue`, `highType`/`highValue`,
  `barMinType`/`barMinValue`, `barMaxType`/`barMaxValue`,
  `axisPosition`, `axisColour`, `gradient`, `minLength`,
  `maxLength`); `conditionalRuleSpec` round-trips custom stops,
  bounds, axis, fading and lengths. `_graded_styles` /
  `gradedStyles` carry axis/fading/lengths into the bar style;
  descriptions name the bounds. JS-mirror agreement tests pin
  parity.
- **Grid UI**: bound type/value controls for every scale end and
  bar end (value disabled for lowest/highest, middle disabled
  with the middle colour), axis/fill/length controls, plain
  hint. Undo/read-only behaviour unchanged.
- **Import/export**: x14 data-bar writer/reader generalised from
  the P28 icon writer (one extension block carries both);
  gradient in the model; ODS fading note. Shape change for the
  coordinator: workbook JSON may now carry `"gradient": true` on
  a data-bar rule; absent behaves exactly as before. No routes/
  tables/settings move.

## Evidence

- New `tests/test_p29_office.py`: 9 tests, all failing-first,
  all passed. Covers custom-bound authoring and live evaluation
  (number/formula/percent scale, formula/percentile bar),
  two-colour and old-spec compatibility, plain refusals, axis
  semantics when drawing, XLSX round-trip (bounds, negative,
  axis, fading, lengths; note gone), ODS round-trip with the
  fading note, a hand-built LibreOffice-shaped x14 file read
  back, JS-mirror parity plus imported-rule edit-rebuild and
  unreadable-bound honesty, UI pins (including no new CSS). One
  P25 pin that asserted the old XLSX negative-bar note updated
  to the expanded behaviour.
- Neighbours: P29+P28+…+P19+P15+P14+P13+P12+P11 office + P10
  sheet + document — 337 passed. Export/import cluster: 8
  failures in the combined run, 24/24 standalone with
  `--cached-embeddings` (the known split-run artifact).
- LibreOffice 24.2.7.2 headless, real conversions: authored
  workbook (number/formula/percent colour scale,
  formula/percentile data bar with negative colour, middle
  axis, axis colour, fading, lengths, 3Stars) Sangam XLSX →
  LibreOffice ODS → Sangam keeps every bound, colour, axis and
  length (only fading drops, as the ODS note names — LibreOffice
  reads Sangam's x14, since the axis/negative survive into its
  ODS); Sangam ODS → LibreOffice XLSX → Sangam keeps everything
  and gains `gradient: true` (LibreOffice's own default spelling
  for a bar it converts); the XLSX also converts to PDF cleanly.
- Browser probe (Playwright/Chromium, desktop 1280 + phone
  390): 18/18 — custom-bound scale adds from the panel, edit
  shows the formula bound back, a 140-percent bound is refused
  plainly, save works, data bar with formula bound/middle
  axis/fading adds, Undo removes it, no sideways scroll, no
  page errors.
- Frontend modules 155/155 parse + link; design-slop 0 FAIL /
  1 deliberate WARN; ruff tests/ clean, spreadsheet.py at its
  1 pre-existing error, document_export.py at its baseline;
  `git diff --check` clean.

## Honest leftovers

- Custom per-icon images in an x14 icon set are still not read
  on XLSX import, and a data bar's border colour / direction in
  x14 are not carried (thresholds, colours, axis and fading
  are). Mixed-type or strict-greater-than (`gte: false`) icon
  thresholds stay uneditable, as do scale/bar bounds with
  `gte: false` or a formula Sangam cannot read.
- Fading bars cannot ride ODS (no spelling); the export note
  names it and Excel keeps it. LibreOffice converting an ODS
  bar to XLSX marks it fading (`gradient="true"`) even when it
  was solid — that is LibreOffice's spelling, read faithfully.
- Stop-if-true still cannot ride ODS; grouped (outline)
  rows/columns still import as hidden rows only; merged-cell
  text still ellipsises (P24); rules over more than 10,000
  cells still export but are not evaluated cell-by-cell.
