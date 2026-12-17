# P51-OFFICE-EVERYDAY — the pure-local tail closes,
# eight no-AI tools

Branch `p51-office`, base `9e82c9ae` (Phase 50
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched, no API keys. No new route, tool, table or
Alembic revision; spreadsheet_core.js and life.js are
lazy modules, so first-load is unchanged (490 B
headroom untouched). Central docs not edited
(coordinator consolidates); the README/ARCHITECTURE
dated Phase 50 clauses keep their 492-functions
numbers, true then.

Verified first, not repeated: GROUPBY/PIVOTBY/
PERCENTOF/TRIMRANGE were built in P50 (492). This
batch takes the whole pure-local tail P50 recorded —
CONCATENATE, PEARSON, GAUSS, PHI, EUROCONVERT,
NUMBERSTRING and the FORECAST.ETS family. After it,
the only Excel names left unbuilt are CELL/INFO
(deliberately `#NAME?`, P48 record) and the service-/
pivot-bound set (leftovers below).

## 1. Office — ten functions, both engines (492 → 502)

- **CONCATENATE(text1, ...)** — the legacy scalar
  join; a multi-cell argument is `#VALUE!` (verified
  in LibreOffice; flattening a range is CONCAT).
- **PEARSON(array1, array2)** — the Pearson
  correlation, CORREL's reading: text/blank pairs
  drop, different shapes `#N/A`, a constant side
  `#DIV/0!`.
- **GAUSS(x) / PHI(x)** — standard-normal area from
  the mean (NORMSDIST(x) − 0.5) and density.
- **EUROCONVERT(number, source, target,
  [full_precision], [triangulation_precision])** —
  the 21 fixed euro rates; zero-decimal targets
  (BEF/ESP/ITL/LUF/SIT) round to whole units, the
  rest to two, same currency returns unrounded,
  triangulation rounds the euro leg first (precision
  under 3 is `#VALUE!`, an unknown currency too).
  Every value checked against LibreOffice.
- **NUMBERSTRING(number, type)** — Chinese number
  text: type 1 ordinary (一百二十三), type 2 formal
  (壹佰贰拾叁), type 3 digit-by-digit (一二三);
  万/亿/兆 groups, 负 for negatives, 点 for the
  fraction; a type outside 1–3 is `#VALUE!`, a
  magnitude from 10^16 is `#NUM!`.
- **FORECAST.ETS(target, values, timeline,
  [seasonality], [data_completion], [aggregation])**
  with **FORECAST.ETS.CONFINT** (confidence radius),
  **FORECAST.ETS.SEASONALITY** (detected period, 1
  when none — LibreOffice's reading, verified) and
  **FORECAST.ETS.STAT** (alpha, beta, gamma, MASE,
  SMAPE, MAE, RMSE, step size). The model is AAA
  exponential smoothing (additive error, trend and
  seasonality) fitted to the entered series by a
  deterministic Nelder-Mead search both engines run
  identically; seasonality 1 auto-detects candidate
  periods from the detrended autocorrelation peaks
  and keeps one only when it beats the trend-only
  model on AIC, 0 is trend only, 2+ is the entered
  period. Duplicate timeline points aggregate
  (average default; count/counta/max/median/min/sum),
  missing points interpolate or read zero, and a
  monthly timeline steps in months. Arguments and
  errors follow Microsoft's documentation: size
  mismatch `#N/A`, a target inside the history
  `#NUM!`, negative or over-8760 seasonality
  `#NUM!`, a period at or past the series length
  `#VALUE!` (LibreOffice), completion/aggregation
  codes outside their ranges `#VALUE!`, confidence
  outside (0, 1) and statistic type outside 1–8
  `#NUM!`. The CONFINT radius is Sangam's stated
  form — normal quantile × fit RMSE × √(steps
  ahead) — so a clean fit reads near zero, as in
  LibreOffice. Fitted numbers are Sangam's own fit
  and can differ in the last digits from Excel's;
  on the clean seasonal series in the tests Sangam
  and LibreOffice agree exactly (28, 38,
  seasonality 4; monthly seasonality 3, step 1,
  forecast 240).

File spelling, verified against LibreOffice
24.2.7.2: CONCATENATE/PEARSON/EUROCONVERT ride bare
in XLSX and ODS and calculate there; GAUSS/PHI ride
`_xlfn.` in XLSX (bare reads `#NAME?`) and bare in
ODS, calculating in both; the ETS four ride `_xlfn.`
in XLSX and `COM.MICROSOFT.` in ODS, calculating in
both; NUMBERSTRING rides `_xlfn.` in both, preserved
there and read `#NAME?` by LibreOffice, so the ODS
export note names it. Sangam-exported XLSX and ODS
files were opened by LibreOffice headless: every
value calculated and matched Sangam except
NUMBERSTRING `#NAME?` in both formats. Existing
defined names with the new spellings keep their
meaning and win at call time; authoring new ones is
refused as formula words. The P48/P49/P50 count pins
rolled 492 → 502.

Evidence: `tests/test_p51_office.py` 15 tests
(failing-first: `#NAME?` before); neighbours
isolated P50–P45 office + P50–P48 everyday **111
passed**; parity probe (not committed) 200 formulas
through both engines — 0 differences beyond 1e-8
relative (max 6.6e-9, the ETS fit), seasonality
detection agreeing (7 on a noisy weekly series, 1
on noisy trend); LibreOffice round-trips above;
`node --check` clean on both touched JS files; ruff
clean on the new tests and back to the pre-existing
counts in the touched Python files.

## 2. Everyday — eight new no-AI tools

Verified absent first (clove, cocoa, mahua, duck,
spirulina, moringa, chironji, camel — zero hits in
`everyday.py`, `life.js`, `feature_tools.py`);
nearest neighbours kept distinct (cardamom/black
pepper, cashew kernels, tendu leaves, egg tray,
mushroom bags, turmeric drying, arecanut, goat/
buffalo milk). All ride existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool,
lazy Calendar module), exact Decimal/paise, plain
refusals, a missing price never fakes a margin,
password maker stays out of the agent tool. Every
yield/rate/price is the user's entered number; the
notes state plainly that Sangam has no live rate
and does not know the yield. The everyday refusal
message now also names the P51 tools.

1. **Clove harvest** (`clove_harvest`): 200 trees at
   4 kg dry clove a tree, sell ₹900/kg, cost
   ₹300,000 → 800 kg, ₹720,000, ₹420,000 over.
2. **Cocoa beans** (`cocoa_beans`): 300 trees at
   40 pods a tree, 35 gram dry beans a pod, sell
   ₹250/kg, cost ₹80,000 → 420 kg, ₹105,000,
   ₹25,000 over.
3. **Mahua flowers** (`mahua_flowers`): 30
   collectors at 12 kg a collector a day, 25 days,
   sell ₹40/kg, cost ₹150,000 → 9,000 kg, ₹360,000,
   ₹210,000 over.
4. **Duck eggs** (`duck_eggs`): 200 ducks at
   0.8 eggs a duck a day, 90 days, sell ₹7/egg, cost
   ₹60,000 → 14,400 eggs, ₹100,800, ₹40,800 over.
5. **Spirulina** (`spirulina`): 10 tanks at 80 gram
   a tank a day, 60 days, sell ₹1,200/kg, cost
   ₹30,000 → 48 kg, ₹57,600, ₹27,600 over.
6. **Moringa powder** (`moringa_powder`): 500 kg
   fresh leaves at 18 kg powder per 100 kg, sell
   ₹400/kg, cost ₹20,000 → 90 kg, ₹36,000, ₹16,000
   over. Over 100 kg per 100 kg refused.
7. **Chironji** (`chironji`): 1,000 kg fruit at
   8 kg kernels per 100 kg fruit, sell ₹900/kg, cost
   ₹40,000 → 80 kg, ₹72,000, ₹32,000 over.
8. **Camel milk** (`camel_milk`): 20 camels at
   5 litre a camel a day, 60 days, sell ₹80/litre,
   cost ₹200,000 → 6,000 litres, ₹480,000, ₹280,000
   over.

Evidence: `tests/test_p51_creative_everyday.py` 9
tests (failing-first); Chromium headless probe: the
eight new life.js options render in a real DOM with
their exact values; neighbours above.

## Honest leftovers

- **CELL/INFO stay `#NAME?` deliberately** (P48
  record: no faked Excel platform identity).
  CUBE*/GETPIVOTDATA/RTD/WEBSERVICE/FILTERXML/
  IMAGE/TRANSLATE/DETECTLANGUAGE/STOCKHISTORY/
  FIELDVALUE remain service- or pivot-bound. Array
  constants (`{1,2;3,4}`), union references and the
  TRIMRANGE dot operators (`A1.:.E10`) still do not
  parse — parser slices of their own. With this
  batch the pure-local Excel catalogue is closed:
  no other recorded pure function gap remains.
- ETS fitted numbers are Sangam's AAA fit, not
  Excel's proprietary optimisation — same arguments,
  errors and clean-series answers, last digits can
  differ on noisy series. Sangam choices where the
  documentation is silent, stated plainly:
  SEASONALITY reads 1 for no pattern (LibreOffice);
  the CONFINT radius form above; beta is the trend
  smoothing step in error-correction form; a
  timeline with no constant step (and not monthly)
  is `#NUM!`; auto-detection tries the first three
  autocorrelation peaks; a filled series past
  200,000 points is `#NUM!` rather than a hang.
  NUMBERSTRING's fraction/negative/magnitude
  readings are Sangam's stated forms (LibreOffice
  cannot calculate it to check against).
- Everyday tools work out only the entered figures:
  picking/drying/grading, fermenting, wages,
  feed/nutrients, washing/grinding, shelling,
  chilling/transport are outside, and no yield or
  rate is known or recommended.

## For the coordinator (RESUME Phase 51 wording)

P51-OFFICE-EVERYDAY: CONCATENATE, PEARSON, GAUSS,
PHI, EUROCONVERT (21 fixed rates, verified),
NUMBERSTRING (Chinese ordinary/formal/digit forms)
and the FORECAST.ETS family (AAA exponential
smoothing, auto seasonality, aggregation/completion,
monthly step, CONFINT/SEASONALITY/STAT) — 10
functions, both engines (492 → 502), closing the
pure-local Excel catalogue; CELL/INFO deliberately
stay `#NAME?`, service-/pivot-bound names remain.
Spellings verified in LibreOffice 24.2.7.2 (ETS
`_xlfn.` XLSX / `COM.MICROSOFT.` ODS calculating in
both; GAUSS/PHI `_xlfn.`/bare; legacy three bare;
NUMBERSTRING `_xlfn.` preserved, `#NAME?` there,
ODS note names it); Sangam-exported files opened by
LibreOffice matched. 200-formula parity, max
relative difference 6.6e-9 (ETS fit). Eight no-AI
everyday tools (clove harvest, cocoa beans, mahua
flowers, duck eggs, spirulina, moringa powder,
chironji, camel milk) on existing surfaces, exact
paise, Chromium DOM probe clean. Counts stay
729/4/0. Evidence: 15 + 9 new tests; neighbours
isolated 111 passed. Commits on `p51-office` from
`9e82c9ae`; not merged, coordinator merges.
