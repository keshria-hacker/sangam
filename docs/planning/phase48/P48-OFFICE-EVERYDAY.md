# P48-OFFICE-EVERYDAY — HYPERLINK/ISFORMULA/
# FORMULATEXT/SHEET/SHEETS/AREAS, eight no-AI tools

Branch `p48-office`, base `f2efba2e` (Phase 47
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched, no API keys. No new route, tool, table or
Alembic revision; spreadsheet_core.js and life.js are
lazy modules, so first-load is unchanged. Central
docs not edited (coordinator consolidates); the
README/ARCHITECTURE dated Phase 47 clauses keep
their 471-functions numbers, true then.

Verified first, not repeated: SUMX2MY2/SUMX2PY2/
SUMXMY2, RANDARRAY and ARRAYTOTEXT/VALUETOTEXT/
NUMBERVALUE were already built in P46-OFFICE
(454 → 461) and BESSEL*/DELTA/GESTEP/FREQUENCY/
REPLACE/EXPAND/ENCODEURL in P47-OFFICE (461 → 471).
This batch takes the next recorded `#NAME?` family
from P47's leftovers.

## 1. Office — the reference-inspection family

Six functions in both engines with identical
semantics (KNOWN_FUNCTIONS 471 → 477):

- **HYPERLINK** — shows the friendly text, or the
  link itself when no friendly text is given;
  numbers coerce to text (all verified in
  LibreOffice). The result is text in the grid;
  Sangam's own cell-link surface is separate (see
  leftovers).
- **ISFORMULA** — reads the cell, not its value:
  TRUE only for a single formula cell (reference,
  defined name, INDIRECT/OFFSET/INDEX all verified);
  a range or a plain value is FALSE (verified).
- **FORMULATEXT** — the stored formula text with
  its `=`; no formula there is `#N/A`, a range is
  `#VALUE!` (both verified), never made-up text.
- **SHEET** — no argument is the sheet the formula
  sits on; a reference reads its sheet; a sheet
  name as text reads that sheet (verified); an
  unknown name is `#N/A` (LibreOffice Err:502,
  verified; Excel's `#N/A` kept).
- **SHEETS** — no argument is the workbook's sheet
  count; a reference spans one sheet (3-D
  references do not parse yet); text is `#VALUE!`
  (verified). LibreOffice also accepts several
  arguments and counts them; Excel takes one, and
  Sangam follows Excel (`#VALUE!`).
- **AREAS** — one reference is one area, through
  INDIRECT/OFFSET/defined names too (verified); a
  plain value is `#VALUE!`. Union references
  (`A1:B2,D1:E2`) still do not parse, so AREAS
  cannot count more than 1 until they do.

File spelling, verified against LibreOffice
24.2.7.2 both directions: HYPERLINK/AREAS are
pre-2007 and ride bare in XLSX and ODS and
calculate in both; ISFORMULA/FORMULATEXT/SHEET/
SHEETS are Excel 2013 — bare they read `#NAME?` in
LibreOffice (verified), with `_xlfn.` in XLSX they
calculate there, and in ODS they ride bare except
FORMULATEXT, whose native ODS spelling is
**FORMULA** (verified by LibreOffice conversion:
`_xlfn.FORMULATEXT` in XLSX becomes `FORMULA` in
ODS and back; Sangam now writes and reads that
mapping). Sangam-exported XLSX and ODS files with
all six were opened by LibreOffice headless and
calculated correctly in both formats (8/8 values,
including `SHEET("Second")`); a LibreOffice-written
ODS re-imports into Sangam calculating correctly.
No ODS export note is needed: all six calculate in
LibreOffice. Existing defined names with the new
spellings keep their meaning and win at call time;
authoring new ones is refused as formula words.

Evidence: `tests/test_p48_office.py` 13 tests
(failing-first: `#NAME?` before); neighbours
isolated P47–P40 office **102 passed**; parity
probe (not committed) 51 formulas through both
engines — **0 differences**; LibreOffice
round-trips above; `node --check` clean; ruff on
the new test and `document.py` clean, on touched
Python the 1 pre-existing PLR0917 (`sort_range`,
present on base), none new. Isolated runs used a
home-cache scratch dir after `/dev/shm` filled with
other Phase 48 batches' scratch (the instructed
`/dev/shm/p48off` ran the first two suites before
filling).

## 2. Everyday — eight new no-AI tools

Verified absent first (jaggery, cashew, rubber, tea
plucking, fish pond, coir, turmeric, goat — zero
hits in `everyday.py`, `life.js`,
`feature_tools.py`); nearest neighbours kept
distinct (sugarcane_juice, coconut_sale,
flower_garland, mushroom_bags, jute_bags,
masala_packets, milk_packets, dung_cakes). All ride
existing surfaces (`POST /everyday/text`,
`everyday_tool` agent tool, lazy Calendar module),
exact Decimal/paise, plain refusals, a missing
price never fakes a margin, password maker stays
out of the agent tool. Every yield/price/rate is
the user's entered number; the notes state plainly
that Sangam has no live rate and does not know the
yield. The everyday refusal message now also names
the P47/P48 tools (it had stopped at umbrella
stock).

1. **Jaggery** (`jaggery_making`): 10 tonne cane at
   100 kg a tonne, sell ₹60/kg, cost ₹45,000 →
   1,000 kg, ₹60,000, ₹15,000 over. Over 1,000 kg a
   tonne refused plainly.
2. **Cashew kernels** (`cashew_kernels`): 500 kg
   raw nuts at 24 kg kernel per 100 kg, sell
   ₹700/kg, cost ₹90,000 → 120 kg, ₹84,000,
   ₹6,000 short. Over 100 kg per 100 kg refused.
3. **Rubber tapping** (`rubber_tapping`): 400 trees
   at 0.4 kg a tree a month, 10 months, sell
   ₹180/kg, cost ₹200,000 → 1,600 kg, ₹288,000,
   ₹88,000 over. Over 12 months refused.
4. **Tea plucking** (`tea_plucking`): 20 workers at
   25 kg a worker a day, 26 days, wage ₹350 a
   worker a day → 13,000 kg leaf, ₹182,000 wages,
   ₹14 wage a kg.
5. **Fish pond** (`fish_pond`): 5,000 fingerlings,
   survived 4,000 at 0.8 kg, sell ₹200/kg, cost
   ₹500,000 → 3,200 kg, ₹640,000, ₹140,000 over.
   Survived over stocked refused plainly.
6. **Coir rope** (`coir_rope`): 100 kg fibre at 12
   metres a kg, sell ₹8/metre, cost ₹6,000 →
   1,200 metres, ₹9,600, ₹3,600 over.
7. **Turmeric drying** (`turmeric_drying`): 20
   quintal fresh at 18 kg dry per quintal, sell
   ₹150/kg, cost ₹40,000 → 360 kg, ₹54,000,
   ₹14,000 over. Over 100 kg per quintal refused.
8. **Goat milk** (`goat_milk`): 15 goats at 1.2
   litre a goat a day, 30 days, sell ₹60/litre,
   cost ₹20,000 → 540 litres, ₹32,400, ₹12,400
   over.

Evidence: `tests/test_p48_creative_everyday.py` 9
tests (failing-first); neighbours isolated P47–P30
creative/everyday **162 passed**; extra edge probes with
exact paise (jaggery 3.3 tonne × 97.5 at ₹62.50 →
₹20,109.38; cashew 333 kg × 23.5 at ₹715.50 →
₹55,991.45; tea wage ₹333.33 → ₹30,333.03,
₹14.31/kg; goat milk → ₹10,117.13) and plain
refusals (zero yield, out-of-order coir cost,
zero price). Chromium probe (Playwright, real browser, fresh scratch DB, no provider): welcome → Begin → sign in, command palette → Open Calendar, everyday form ran all eight with correct results, mobile 390px overflow 0 and goat-milk re-run, **13/13 checks, 0 page errors**, life.js not requested on first load.

## Honest leftovers

- **CELL/INFO stay `#NAME?` deliberately.** INFO's
  `system`/`release`/`osversion`/`directory` and
  CELL's `filename`/`format`/`width` answers would
  need Sangam to fake an Excel/Windows identity or
  invent format codes for its five format kinds —
  LibreOffice itself answers `LINUX`, `420(Build:2)`
  and format code `F0`/`G` inconsistently with
  Excel (verified). That is a product decision
  (what identity should Sangam claim?), not a
  slice. BAHTTEXT/PHONETIC/ASC/JIS and the DBCS
  byte family (LEFTB/RIGHTB/MIDB/LENB/FINDB/
  SEARCHB/REPLACEB) name a possible next slice;
  CUBE*/GETPIVOTDATA/RTD/WEBSERVICE/FILTERXML/
  IMAGE/TRANSLATE/DETECTLANGUAGE/STOCKHISTORY/
  FIELDVALUE/GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE
  remain service- or pivot-bound. Array constants
  (`{1,2;3,4}`) and union references still do not
  parse — parser slices of their own; AREAS counts
  1 until unions land.
- HYPERLINK's result is display text; the grid
  does not make a HYPERLINK formula cell clickable
  (Sangam's own cell links, imported from files,
  already are). Making formula hyperlinks clickable
  is a grid-UI slice, not done here. A blank
  friendly-text cell reads as empty text (Sangam's
  text coercion everywhere), where LibreOffice
  shows `0`.
- SHEET of an unknown sheet name is `#N/A`
  (Excel) where LibreOffice gives Err:502;
  SHEETS with several arguments is `#VALUE!`
  (Excel) where LibreOffice counts them. Both
  divergences are deliberate and recorded.
- Everyday tools work out only the entered figures:
  cane crushing/fuel, cashew grading/brokens,
  rubber dry-content/rain days, made-tea out-turn,
  fish feed beyond cost, coir retting/wastage,
  turmeric polishing/grading, goat dry days/kids'
  share are outside, and no yield or rate is known
  or recommended.

## For the coordinator (RESUME Phase 48 wording)

P48-OFFICE-EVERYDAY: HYPERLINK/AREAS (bare in
XLSX/ODS) and ISFORMULA/FORMULATEXT/SHEET/SHEETS
(Excel 2013, `_xlfn.` in XLSX, bare in ODS with
FORMULATEXT as native ODS FORMULA) — 6 functions,
both engines (471 → 477), LibreOffice 24.2.7.2
verified both directions and calculating
Sangam-exported files in both formats, 51-formula
parity 0 diffs; CELL/INFO deliberately stay
`#NAME?` (no faked Excel platform identity). Eight
no-AI everyday tools (jaggery, cashew kernels,
rubber tapping, tea plucking, fish pond, coir
rope, turmeric drying, goat milk) on existing
surfaces, exact paise. Counts stay 729/4/0.
Evidence: 13 + 9 new tests; neighbours isolated
102 office, 162 creative/everyday. Commits office
`9918fdeb`, everyday `62234953`, docs on
`p48-office` from `f2efba2e`; not merged,
coordinator merges.
