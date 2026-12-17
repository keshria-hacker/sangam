# P50-OFFICE-EVERYDAY — aggregation family,
# eight no-AI tools

Branch `p50-office`, base `5949e1fd` (Phase 49
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched, no API keys. No new route, tool, table or
Alembic revision; spreadsheet_core.js and life.js are
lazy modules, so first-load is unchanged. Central
docs not edited (coordinator consolidates); the
README/ARCHITECTURE dated Phase 49 clauses keep
their 488-functions numbers, true then.

Verified first, not repeated: SUMX*/RANDARRAY/
ARRAYTOTEXT were built in P46-OFFICE, the reference
family in P48 and the DBCS family in P49 (488). This
batch takes the modern aggregation group recorded
since P46 — GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE.
They were grouped there with the service-bound
names, but all four are pure local calculation, so
they are built honestly here; the service-bound
names stay unbuilt (leftovers below).

## 1. Office — GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE

Four functions in both engines with identical
semantics (KNOWN_FUNCTIONS 488 → 492), following
Microsoft's documented behaviour (LibreOffice
cannot calculate them — see spelling below):

- **PERCENTOF(subset, totalset)** — SUM(subset) /
  SUM(totalset); a zero total is `#DIV/0!`.
- **TRIMRANGE(range, [trim_rows], [trim_cols])** —
  outer blank rows/columns excluded per code
  0 none / 1 leading / 2 trailing / 3 both
  (default 3); interior blanks stay; an all-blank
  range is `#CALC!` unless both codes are 0. The
  dot trim-reference operators (`A1.:.E10`) are a
  parser slice of their own, not built here.
- **GROUPBY(row_fields, values, function,
  [field_headers], [total_depth], [sort_order],
  [filter_array], [field_relationship])** — groups
  sorted ascending by the fields by default;
  field_headers missing = automatic (first values
  cell text + second number reads as a header row,
  shown only with multiple levels), 0/1/2/3 as
  documented, generated headers `Row Field n` /
  `Value n`; total_depth missing = grand total and
  subtotals where possible, 0/1/2/-1/-2 as
  documented (`Total` alone, `Grand Total` with
  subtotals, subtotal rows labelled by their
  prefix); sort_order by field column or by the
  aggregated values column (siblings ordered inside
  each parent, hierarchy kept; a vector sorts by
  fields only); filter_array keeps TRUE rows;
  field_relationship 1 sorts flat and drops
  subtotals. Multiple values columns and an
  HSTACK vector of aggregators line up positionally
  (one of either broadcasts).
- **PIVOTBY(row_fields, col_fields, values,
  function, [field_headers], [row_total_depth],
  [row_sort_order], [col_total_depth],
  [col_sort_order], [filter_array],
  [relative_to])** — the two-axis matrix, totals
  on both axes, empty intersections blank,
  relative_to 0 column / 1 row / 2 grand /
  3 parent column / 4 parent row totals for
  two-argument aggregators.
- **Eta-reduced aggregators** — a bare function
  name (SUM, AVERAGE, PERCENTOF, ...) reads as a
  lambda in the aggregator slot, and now also in
  BYROW/BYCOL/MAP/REDUCE/SCAN/MAKEARRAY, as in
  Excel. A LET/defined-name lambda with that
  spelling still wins; an unknown bare name stays
  `#NAME?`, a non-lambda is `#VALUE!` in
  GROUPBY/PIVOTBY and `#CALC!` in the helpers.
  One-argument aggregators read the subset;
  two-argument ones (PERCENTOF, or
  `LAMBDA(subset,totalset,...)`) also read the
  totalset. A VSTACK aggregator vector (row-wise
  layout) is refused `#VALUE!` rather than guessed.

File spelling, verified against LibreOffice
24.2.7.2 both directions: all four ride `_xlfn.`
in XLSX and ODS, eta `_xlfn.SUM` included (export
writes the prefix for a bare known function in
argument position; import reads it back).
LibreOffice preserves every spelling through
XLSX→ODS and ODS→XLSX conversion and reads all
four `#NAME?` in both formats, so the ODS export
note names them and Excel/Sangam calculate them.
Sangam-exported XLSX and ODS files were opened by
LibreOffice headless to verify exactly that.
Existing defined names with the new spellings keep
their meaning and win at call time; authoring new
ones is refused as formula words. The P48/P49
count pins rolled 488 → 492.

Evidence: `tests/test_p50_office.py` 17 tests
(failing-first: 24 of 26 new tests failed before
across both files); neighbours isolated P49–P40
office **129 passed**; parity probe (not committed)
60 formulas through both engines — **0
differences**; LibreOffice round-trips above;
`node --check` clean on both touched JS files;
ruff clean on the new tests, no new errors in the
added Python ranges.

## 2. Everyday — eight new no-AI tools

Verified absent first (pepper, sesame, raisin,
tamarind, wool, prawn, drumstick, tendu — zero hits
in `everyday.py`, `life.js`, `feature_tools.py`);
nearest neighbours kept distinct (masala_packets,
mustard_oil/groundnut_oil, turmeric/cardamom
drying, pickle_jars, goat/buffalo milk, fish_pond,
arecanut_harvest, paan_leaves). All ride existing
surfaces (`POST /everyday/text`, `everyday_tool`
agent tool, lazy Calendar module), exact
Decimal/paise, plain refusals, a missing price
never fakes a margin, password maker stays out of
the agent tool. Every yield/rate/price is the
user's entered number; the notes state plainly
that Sangam has no live rate and does not know the
yield. The everyday refusal message now also
names the P50 tools. (`drumstick` is the action
name: the everyday route caps action names at 16
characters, which `drumstick_harvest` broke —
caught by the route test, renamed before commit.)

1. **Black pepper** (`black_pepper`): 500 vines at
   2.5 kg dry pepper a vine, sell ₹600/kg, cost
   ₹400,000 → 1,250 kg, ₹750,000, ₹350,000 over.
2. **Sesame oil** (`sesame_oil`): 10 quintal seed
   at 42 litre a quintal, sell ₹280/litre, cost
   ₹90,000 → 420 litres, ₹117,600, ₹27,600 over.
3. **Raisin drying** (`raisin_drying`): 1,000 kg
   fresh grapes at 25 kg raisin per 100 kg, sell
   ₹220/kg, cost ₹30,000 → 250 kg, ₹55,000,
   ₹25,000 over. Over 100 kg per 100 kg refused.
4. **Tamarind pulp** (`tamarind_pulp`): 800 kg pods
   at 55 kg pulp per 100 kg pods, sell ₹180/kg,
   cost ₹50,000 → 440 kg, ₹79,200, ₹29,200 over.
5. **Wool shearing** (`wool_shearing`): 200 sheep
   at 1.8 kg wool a sheep, sell ₹90/kg, cost
   ₹20,000 → 360 kg, ₹32,400, ₹12,400 over.
6. **Prawn pond** (`prawn_pond`): 3 ponds at 800 kg
   prawns a pond, sell ₹450/kg, cost ₹700,000 →
   2,400 kg, ₹1,080,000, ₹380,000 over.
7. **Drumstick** (`drumstick`): 300 trees at 18 kg
   pods a tree, sell ₹60/kg, cost ₹200,000 →
   5,400 kg, ₹324,000, ₹124,000 over.
8. **Tendu leaves** (`tendu_leaves`): 40 collectors
   at 25 bundles a collector a day, 20 days, sell
   ₹8/bundle, cost ₹100,000 → 20,000 bundles,
   ₹160,000, ₹60,000 over.

Evidence: `tests/test_p50_creative_everyday.py` 9
tests (failing-first); neighbours isolated P49–P30
creative/everyday **180 passed**; extra edge probes
with exact paise (black pepper 333 vines × 2.35 kg
at ₹612.50 → ₹479,311.88; sesame → ₹82,891.06;
raisin → ₹65,227.70; wool → ₹19,779.38; tendu →
₹103,083.75) and plain refusals (zero yield, zero
price, cost before sell never fakes a margin).

## Honest leftovers

- **CELL/INFO stay `#NAME?` deliberately** (P48
  record: no faked Excel platform identity).
  CUBE*/GETPIVOTDATA/RTD/WEBSERVICE/FILTERXML/
  IMAGE/TRANSLATE/DETECTLANGUAGE/STOCKHISTORY/
  FIELDVALUE remain service- or pivot-bound.
  Array constants (`{1,2;3,4}`), union references
  and the TRIMRANGE dot operators (`A1.:.E10`)
  still do not parse — parser slices of their own.
  Other honest gaps found by audit and not built
  here: CONCATENATE, PEARSON, GAUSS, PHI,
  EUROCONVERT, NUMBERSTRING, FORECAST.ETS family.
- GROUPBY/PIVOTBY semantics follow Microsoft's
  documentation, not a LibreOffice oracle (it
  reads them `#NAME?`). Sangam choices where the
  documentation is silent, stated plainly: a
  VSTACK aggregator vector is `#VALUE!`; total
  depth past the field count caps at the field
  count; field_relationship 1 suppresses subtotals
  but keeps the grand total; generated PIVOTBY
  column headers read `Column Field n`; a filter
  that keeps no rows is `#CALC!`; eta-reduced
  names are accepted for any known function, wider
  than Excel's eta list. Blank groups sort last
  and label blank, text groups case-insensitively,
  as SORT/UNIQUE already read them.
- Everyday tools work out only the entered figures:
  picking/drying/grading, cake value, dipping,
  shelling/seed value, washing, seed/feed/survival,
  picking rounds, wages/rejection are outside, and
  no yield or rate is known or recommended.

## For the coordinator (RESUME Phase 50 wording)

P50-OFFICE-EVERYDAY: GROUPBY/PIVOTBY/PERCENTOF/
TRIMRANGE (all `_xlfn.` in XLSX and ODS, eta
`_xlfn.SUM` included; LibreOffice 24.2.7.2
preserves the spellings both directions, reads
them `#NAME?`, ODS note names them) — 4 functions,
both engines (488 → 492), eta-reduced aggregators
also in BYROW/BYCOL/MAP, 60-formula parity 0
diffs; CELL/INFO deliberately stay `#NAME?`.
Eight no-AI everyday tools (black pepper, sesame
oil, raisin drying, tamarind pulp, wool shearing,
prawn pond, drumstick, tendu leaves) on existing
surfaces, exact paise. Counts stay 729/4/0.
Evidence: 17 + 9 new tests; neighbours isolated
129 office, 180 creative/everyday. Commits office
`6e4b1abf`, everyday `ed747c9b`, docs on
`p50-office` from `5949e1fd`; not merged,
coordinator merges.
