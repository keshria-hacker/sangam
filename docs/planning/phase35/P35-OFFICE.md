# P35-OFFICE — _xlpm spelling, ODS hidden/dotted names, literal-title chart re-link

Branch `p35-office`, base `9b7756df` (Phase 34 COMPLETE),
code commit `146fc9dc`.
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and the
language hold untouched. No UI change (the Named ranges
panel already shows hidden/dotted names); Phase 23 UI laws
and DESIGN.md untouched.

## Audit

Phase 34 left four named office leftovers that could close
honestly: XLSX export did not rewrite LET/LAMBDA parameters
to Excel's `_xlpm.` prefix, the hidden flag was lost in
ODS, a dotted workbook name used as an ODS validation
source read back sheet-qualified, and a chart whose heading
row is a literal series title could not re-link to a name
including the heading. All four landed. (The remaining
P34 leftovers are external or by design: LibreOffice
cannot calculate LAMBDA/helpers and drops name-referencing
series in conversion; two names on one chart's cells stay
ambiguous; relative defined-name references read as
written.)

## What landed

### 1. Excel's `_xlpm.` spelling on XLSX export

- `_xlsx_formula` is now scope-aware: LET binders and every
  use gain `_xlpm.`, LAMBDA parameters (optional ones as
  `[_xlpm.z]`) and body uses likewise, nested/shadowing
  scopes exact, a LET value reads only the variables bound
  before it (as the evaluator does), a bound lambda called
  by name is `_xlpm.f(3)`. String literals, sheet-qualified
  names and defined names (dotted included) are never
  touched; a formula already in Excel's spelling comes
  back unchanged, never `_xlpm._xlpm.`.
- The same spelling now rides custom checking-rule and
  highlight-rule formulas, which previously exported bare
  (`=LET(...)` with no `_xlfn.`/`_xlpm.`).
- ODS keeps the bare spelling LibreOffice preserves
  (verified: it carries `_xlpm.` through XLSX→ODS too,
  and Sangam evaluates either).

### 2. Hidden defined names in ODS

- A hidden name pointing at cells exports as
  `table:range-usable-as="hidden"` — LibreOffice's own
  spelling, verified both ways (its XLSX→ODS writes it,
  its ODS→XLSX reads it back `hidden="true"`) — and
  imports back hidden, sheet-local included.
- A hidden name holding a formula/value has no ODS hidden
  spelling LibreOffice reads (verified: it drops the flag
  on named-expressions, and ignores the attribute if
  written). It still travels, and both the ODS export
  note and `export_notes` name it plainly with the Excel
  alternative — never a silent show.

### 3. Dotted workbook names in ODS sources

- ODS spells a sheet-local name `Sheet.Name`, identical to
  a workbook name with a dot (`My.Name`). Import now
  separates them against the workbook's real sheets and
  names (longest real-sheet prefix holding a local name
  wins, else the whole dotted text as a workbook name):
  a checking-rule list reading `My.Name` imports reading
  `My.Name` and validates against its cells (before: it
  read `My!Name`, pointing nowhere), a sheet-local
  `Data!My.List` still reads local, and a chart series
  referencing `My.Values` resolves to its cells.
- Genuinely ambiguous (sheet `My` with local `Name` AND
  workbook `My.Name`): the file cannot tell them apart,
  so the sheet-local reading is kept, as before.

### 4. Literal series title re-links a named heading table

- A literal series title (typed words) is captured on
  import — XLSX `title.v`, ODS `loext:label-string`
  (LibreOffice's spelling, verified in its conversion).
  When the one name pointing at the chart's cells plus
  the heading row above has that literal as its heading
  words, the chart re-links to the name (exact-width, or
  wider-table with plotted columns pinned, as P34) and
  its fallback range follows the table. Plot, labels and
  series name are unchanged.
- No literal, or words that are not the heading's: no
  evidence, no guess — the chart keeps plotting its
  cells unlinked, exactly as before. Tier order stays
  exact > heading > wider > heading+wider; ambiguity in
  the winning tier never falls through to a guess.

## Evidence

- Focused: `tests/test_p35_office.py` (9 tests) +
  `test_p34_office.py` — **19 passed**.
- Neighbours: P35–P19 office **194 passed**; P15–P11
  office + P10 sheet/slides **80 passed**, 1 failure
  (P10 slides PPTX picture) that passes standalone in
  both this worktree and the base repo — split-run
  artifact, unrelated to office formulas.
- LibreOffice **24.2.7.2** real round-trip, both ways:
  Sangam ODS (dotted-name validation, hidden `Secret`,
  hidden formula `SecretFn`, LET cell) → LibreOffice
  XLSX → Sangam: validation reads `My.Name`, `Secret`
  hidden, LET evaluates 6. Sangam XLSX (`_xlpm.` LET +
  named LAMBDA) → LibreOffice ODS → Sangam: `Secret`
  hidden via `range-usable-as="hidden"`, validation
  `My.Name`, `_xlpm.` spelling preserved by LibreOffice
  and evaluated by Sangam (6). Literal-title chart:
  Excel-style XLSX and its LibreOffice ODS conversion
  both import re-linked (`name: "Sales"`, range A5:B7,
  values [10, 20]).
- Browser probe (Playwright Chromium, real grid module +
  stylesheet, ODS-round-tripped workbook, 1280px and
  390px): **12/12 checks** — `_xlpm.` LET cell calculates,
  chart caption `Sales (A5:B7)`, Named ranges panel opens
  (`aria-expanded` truthful) listing `My.Name` and
  `Secret`, no sideways scroll at phone width, no page
  errors.
- `git diff --check` clean; ruff on touched Python: 1
  pre-existing error (PLR0917, present on base), none
  new; new test file ruff-clean.

## Honest leftovers

- LibreOffice cannot calculate LET/LAMBDA/helpers
  (unchanged, verified); Excel can. Sangam evaluates and
  now writes Excel's exact `_xlpm.` spelling, but that
  spelling was still not verified against real Excel
  here — only against LibreOffice preservation and
  Sangam's own reader.
- A hidden formula/value name shows in LibreOffice's
  name lists from ODS (no spelling it reads); the export
  note names it. Excel keeps it hidden.
- Dotted-name ambiguity when both readings exist (sheet
  `My` + local `Name` vs workbook `My.Name`) keeps the
  sheet-local reading; the ODS file itself is ambiguous.
- A literal series title that does not match the heading
  words, or a chart with no series title, still does not
  re-link to a heading-including name — by design, no
  guessing. Two names on exactly a chart's cells stay
  ambiguous (P34). Defined-name relative references read
  as written (unchanged).

## For the coordinator (RESUME Phase 35 wording)

P35-OFFICE: Excel `_xlpm.` LET/LAMBDA variable spelling
on XLSX export (scope-aware, cells/names/rules; ODS keeps
LibreOffice's bare spelling), hidden defined names
round-trip ODS (`range-usable-as="hidden"`, formula names
named in the export note), dotted workbook names separate
from sheet-local in ODS validation/chart sources, literal
series title re-links a named heading table (XLSX + ODS,
no-match never guessed). Counts stay 729/4/0. Evidence:
274 office tests passed incl. 9 new (1 P10 slides
artifact standalone-green), LibreOffice 24.2.7.2
round-trip both
directions, Chromium probe 12/12 at 1280/390px.
