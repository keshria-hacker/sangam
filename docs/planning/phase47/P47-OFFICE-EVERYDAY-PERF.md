# P47-OFFICE-EVERYDAY-PERF — Bessel/DELTA/GESTEP/
# FREQUENCY/REPLACE/EXPAND/ENCODEURL, eight no-AI
# tools, per-evaluator parse cache

Branch `p47-office-perf`, base `db5f70f8` (Phase 46
COMPLETE, 1,770 commits). Counts stay **729
Implemented / 4 Partially / 0 Not implemented**; the
4 Partials (SG-0095/0184/0189/0676) are untouched.
No push, no packaging, flagged decisions and the
language hold untouched, no API keys. No new route,
tool, table or Alembic revision; first-load unchanged
at **444,427 B gz** (budget 455,000 not raised;
spreadsheet_core.js and life.js are lazy modules,
probe-verified for life.js). RESUME head not edited
(coordinator consolidates); ARCHITECTURE/README
dated Phase 46 clauses keep their numbers (461
functions was true then).

## 1. Office — the next recorded `#NAME?` family

P46-OFFICE recorded the wider audit tail. This batch
builds ten of them in both engines with identical
semantics (KNOWN_FUNCTIONS 461 → 471):

- **BESSELI/J/K/Y** — integer order (truncates),
  series for moderate x, Hankel asymptotic expansion
  for x ≥ 15 with order ≤ x/2, identical steps in
  Python and JS. K/Y at x ≤ 0 and a negative order
  are `#NUM!` (Excel; LibreOffice Err:502, verified),
  text is `#VALUE!`, a blank reads 0, negative x for
  J/I follows (−1)^n (verified). Sangam's values are
  the accurate series values: LibreOffice/Excel
  BESSELK differs by about 1e-8 relative (their
  polynomial approximation, verified against the
  series definition — e.g. BESSELK(1.5,2) accurate
  0.5836559633 vs LibreOffice 0.5836559706), so K
  assertions use 1e-7 tolerance against LibreOffice
  figures. Overflow and order/argument pairs past
  the iteration cap are an honest `#NUM!`.
- **DELTA / GESTEP** — second argument defaults 0,
  numeric text and TRUE coerce, plain text is
  `#VALUE!` (all verified in LibreOffice).
- **FREQUENCY** — vertical (bins+1)×1 array that
  spills; bins read in ascending order however
  written; in a range, text/blanks are ignored and
  booleans count as 1/0, while a scalar text/blank
  data or bin is `#VALUE!`; an error cell propagates
  (all verified).
- **REPLACE** — start/count truncate, start past the
  end appends, zero count inserts, numbers coerce
  to text; start under 1 or count under 0 is
  `#VALUE!` (Excel; LibreOffice Err:502, verified).
- **EXPAND** — Excel 365 documented behaviour
  (LibreOffice 24.2 reads it `#NAME?` in every
  spelling, verified, and preserves the formula):
  omitted rows/columns keep the current dimension,
  shrinking is `#VALUE!`, the pad defaults to a real
  `#N/A` error element (ISNA sees it, SUM propagates
  it, COUNT ignores it — as in Excel; the same
  error-element surfaces were fixed in both engines
  for INDEX/spill-overlay/anchor reads), the
  10,000-cell cap applies as with SEQUENCE.
- **ENCODEURL** — percent-encodes UTF-8 bytes except
  the RFC 3986 unreserved set, array argument
  answers element by element.

File spelling, verified against LibreOffice 24.2.7.2
both directions (11 formulas): the pre-2007 eight
(BESSEL*/DELTA/GESTEP/FREQUENCY/REPLACE) ride bare
in XLSX and ODS and calculate in both; ENCODEURL
rides `_xlfn.` in XLSX and `COM.MICROSOFT.` in ODS
and calculates in both (bare and ODS `_xlfn.` read
`#NAME?` — probed); EXPAND rides `_xlfn._xlws.`,
reads `#NAME?` in LibreOffice in both formats, is
preserved through its XLSX↔ODS conversions, the ODS
export note names it, and Sangam re-imports the
converted files calculating all 11 correctly
(0 diffs). Existing defined names with the new
spellings keep their meaning and win at call time;
authoring new ones is refused as formula words.

Evidence: `tests/test_p47_office.py` 15 tests
(failing-first: `#NAME?` before); neighbours
isolated (`/dev/shm/p47off`) P47–P40 office **102
passed**; parity probe (not committed) 86 formulas
through both engines — 0 differences at relative
1e-8, max relative diff 4e-9 (BESSELK(10,5), the
logarithmic-series cancellation zone; J/Y diffs
≤1.6e-11); LibreOffice round-trips above;
`node --check` clean; ruff on the new test clean, on
touched Python the 1 pre-existing PLR0917
(`sort_range`, present on base), none new.

## 2. Creative/everyday — eight new no-AI tools

Verified absent first (mustard/ghani, vermicompost,
beehive/honey, silk/cocoon, cold storage, paan, rice
milling/paddy, gym — zero hits in `everyday.py`,
`life.js`, `feature_tools.py`); nearest neighbours
kept distinct (flour_mill, nursery_trays,
flower_garland, biogas_yield, sugarcane_juice,
tuition_classes, room_rent_split, mushroom_bags).
All ride existing surfaces (`POST /everyday/text`,
`everyday_tool` agent tool, lazy Calendar module),
exact Decimal/paise, plain refusals, a missing price
never fakes a margin, password maker stays out of
the agent tool. Every yield/price/rate is the user's
entered number; the notes state plainly that Sangam
has no live rate and does not know the yield.

1. **Mustard oil** (`mustard_oil`): 100 kg seed at
   0.35 litre a kg, sell ₹180/litre, cost ₹8,000 →
   35 litres, ₹6,300, ₹1,700 short. Over 1 litre a
   kg refused plainly.
2. **Vermicompost** (`vermicompost`): 10 beds at
   200 kg a bed, sell ₹8/kg, cost ₹5,000 → 2,000 kg,
   ₹16,000, ₹11,000 over.
3. **Beehive honey** (`beehive_honey`): 20 boxes at
   12 kg a box, sell ₹400/kg, cost ₹30,000 → 240 kg,
   ₹96,000, ₹66,000 over.
4. **Silk cocoons** (`silk_cocoons`): 50 trays at
   8 kg a tray, sell ₹450/kg, cost ₹60,000 → 400 kg,
   ₹180,000, ₹120,000 over.
5. **Cold storage** (`cold_storage`): 200 bags,
   6 months, rent ₹120 a bag a month, handling
   ₹30 a bag → ₹144,000 rent + ₹6,000 handling =
   ₹150,000, ₹25,000 a month.
6. **Paan leaves** (`paan_leaves`): 40 bundles of
   100, sell ₹2 a leaf, spoilt 200, cost ₹3,000 →
   3,800 sellable, ₹7,600, ₹4,600 over.
7. **Rice milling** (`rice_milling`): 100 quintal
   paddy at 67 kg rice per quintal, sell
   ₹2,200/quintal, cost ₹150,000 → 6,700 kg,
   ₹147,400, ₹2,600 short. Out-turn over 100 kg per
   quintal refused plainly.
8. **Gym members** (`gym_members`): 120 members at
   ₹800 a month, cost ₹60,000 a month → ₹96,000
   income, ₹36,000 over, ₹500 cost a member.

Evidence: `tests/test_p47_creative_everyday.py` 9
tests (failing-first); neighbours isolated P47–P30
creative + P18/P19 everyday **176 passed** (P46's
same set was 167, +9 new); Chromium probe
(Playwright, real browser, fresh scratch DB, no
provider): welcome → Begin → create account through
the real UI, command palette → Open Calendar,
everyday form ran all eight with correct results,
mobile 390px overflow 0 and gym re-run, **13/13
checks, 0 page errors**, life.js not requested on
first load; design-slop 0 FAIL / 1 deliberate WARN;
extra edge probes with exact paise (e.g. mustard
33.3 kg × 0.345 at ₹175.50 → ₹2,016.23; cold
storage 137 bags → ₹82,885) and plain refusals
(zero yield, zero months, zero fee, out-of-order
paan spoilt/cost).

## 3. Perf — per-evaluator parse cache, measured

Audit: remaining frontend polls are already
conditional/hidden-aware (P39–P46, re-checked:
settings sync and approvals strip are ETag
conditional), backend import is already lean (no
heavy library eager), and the P46 leftovers (file
walk O(tree), first-tick reminder recording, ended
recurring series) each need a semantics decision,
not a slice. The measured win found instead:
spreadsheet recalculation parsed every formula
twice on large sheets. The spill scan parses each
formula once and evaluation reuses the tree through
the global LRU (4,096 entries) — but a sheet with
more distinct formulas than that thrashes the LRU
to **0 hits** under cyclic access.

Measured before (shared throttled VM; fixture 5,999
distinct formulas — a 5,000-cell chain plus 999
running-total SUMs; global cache cleared each run,
median of 7): **0.191 s**, parse cache 11,998
misses / 0 hits. The evaluator now keeps its own
parse cache, bounded by the workbook and freed with
it (no global growth, weak-laptop safe; trees never
mutated, parse errors still uncached). Measured
after, same fixture and method, two runs: median
**0.137–0.140 s (about 28% faster)**, 5,999 misses;
a small 100-cell workbook is unchanged at about
1.15 ms median; first-load unchanged 444,427 B gz.

Evidence: `tests/test_p47_perf.py` 2 tests pinning
the miss count (≤5,999, was 11,998) and identical
results incl. spill/defined-name/error cells;
neighbours isolated: 67 office/perf (P47–P43) +
19 perf (P46–P43) passed.

## Honest leftovers

- LibreOffice 24.2 cannot calculate EXPAND in any
  spelling or format (`#NAME?`, verified); in Excel
  and Sangam it calculates, and LibreOffice
  preserves its formula through conversion. Its
  semantics follow Excel's documented behaviour,
  not a LibreOffice-verified oracle; a blank-cell
  rows/columns argument reads as 0 and is therefore
  `#VALUE!` (shrinking), unverified against Excel.
- Bessel K/Y logarithmic-series cancellation makes
  Python/JS differ by up to ~4e-9 relative in the
  worst probed zone (K(10,5)); both are far closer
  to the true value than LibreOffice/Excel's ~1e-8
  BESSELK approximation. Order/argument pairs past
  the iteration cap (e.g. BESSELY with order over
  100,000 away from the asymptotic zone) are an
  honest `#NUM!`, where Excel still computes.
- EXPAND of a range containing an error cell
  propagates that error for the whole formula (the
  existing TAKE/DROP/HSTACK behaviour), where Excel
  preserves the error as an element; aggregates
  other than SUM/AVERAGE/MIN/MAX/COUNT may still
  ignore an error element in an array argument
  (the pre-existing WRAPROWS pad behaviour).
- Still `#NAME?`, not in this slice: AREAS (needs a
  union-reference parser first — AREAS without
  unions is always 1), CELL/INFO/ISFORMULA/
  FORMULATEXT/SHEET/SHEETS, HYPERLINK, BAHTTEXT/
  PHONETIC/ASC/JIS name possible next slices;
  CUBE*/GETPIVOTDATA/RTD/WEBSERVICE/FILTERXML/
  IMAGE/TRANSLATE/DETECTLANGUAGE/STOCKHISTORY/
  FIELDVALUE/GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE
  remain service- or pivot-bound and need a product
  decision. Array constants (`{1,2;3,4}`) still do
  not parse — a parser slice of its own.
- Everyday tools work out only the entered figures:
  mustard cake, compost inputs, hive feeding,
  cocoon disease loss, storage weight loss/spoilage,
  paan accompaniments, rice husk/bran/broken, gym
  churn and joining fees are outside, and no yield
  or rate is known or recommended.
- Perf: the JS engine still parses per evaluation
  (its parse cache is the same global shape); the
  Python win is recalculation/export/agent-tool
  paths. The P46 perf leftovers stand as recorded.

## For the coordinator (RESUME Phase 47 wording)

P47-OFFICE-EVERYDAY-PERF: BESSELI/J/K/Y (series +
Hankel asymptotic, accurate values; LibreOffice/
Excel BESSELK ~1e-8 off), DELTA, GESTEP, FREQUENCY
(spilling, bins sorted, range text ignored, scalar
text/blank `#VALUE!`), REPLACE, EXPAND (real `#N/A`
pad error element; `_xlfn._xlws.`, LibreOffice
`#NAME?` preserved + export note) and ENCODEURL
(`_xlfn.` XLSX / `COM.MICROSOFT.` ODS, calculates in
LibreOffice both ways) — 10 functions, both engines
(461 → 471), pre-2007 eight bare in XLSX/ODS
verified against LibreOffice 24.2.7.2 both
directions, re-import 0 diffs, 86-formula parity
max rel diff 4e-9. Eight no-AI everyday tools
(mustard oil, vermicompost, beehive honey, silk
cocoons, cold storage, paan leaves, rice milling,
gym members) on existing surfaces, exact paise,
Chromium probe 13/13. Per-evaluator formula parse
cache: large-sheet recalc median 0.191 → 0.137 s
measured (~28%), parse misses 11,998 → 5,999,
first-load unchanged 444,427 B gz. Counts stay
729/4/0. Evidence: 15 + 9 + 2 new tests; neighbours
isolated 102 office, 176 creative/everyday, 67 + 19
office/perf. Commits office `2641988d`, everyday
`adea8c6b`, perf `70190c48` on `p47-office-perf`
from `db5f70f8`; not merged, coordinator merges.
