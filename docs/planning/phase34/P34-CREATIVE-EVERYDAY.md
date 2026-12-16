# P34-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p34-creative`, base `552c7cc7` (Phase 33 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 567 test files / 561 top-level — ARCHITECTURE.md
count is the coordinator's to update at merge, per batch rule).
DESIGN.md followed: plain labels first ("Gold price", "Daily
wage", "Sheet cutting", "Bus pass or tickets"), no new visual
language, no duplicate title bar, options added to the existing
everyday select in the lazy Calendar module so first load does
not grow. Approval rules preserved: `everyday_tool` stays
read-only pure compute. Password maker stays out of the agent
tool (pinned by test). All eight new tools are agent-exposed:
each is pure arithmetic on numbers the user enters, with the
rate/price/wage/fare decision explicitly never taken.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P33 record and earlier (slab bill/CGPA/steel/plaster/EV/
recharge/grain/dilution; rainwater/LPG/stairs/power bank/video
size/typing/rent rise; concrete/solar/appliance/field/list
total/numbers/music; unit price, shop margin, cash, inverter,
download, bricks, wallpaper; print size/fabric/knitting/
garden/tempo/tank; recipe, paint/tiles, travel, pay, tip/
split, SRT/VTT, exact-paise money, fuel/electricity/marks+
attendance, SIP/clock/fractions, units, ratio/Roman, amount
in words/percent, colour, QR, money/date tools, photo ops).
Verified absent (searched `everyday.py`, `life.js`, plus the
wider backend/frontend for gold karat/making charge, daily
wage/overtime, printing/photocopy cost, milk bill, plywood
sheet cutting, yarn balls, pump fill, bus pass): all eight
below. "Yarn" existed only as a package-manager name in the
code agent. BMI/shoe-size style tables again not chosen
(health/brand-varying tables would need guessing). No medical
or financial advice: every rate, wage, fare and price below
is the user's own entered number — Sangam does the arithmetic
and refuses plainly when the input needed for honesty is
missing (karat above 24, advance above earnings, a piece
bigger than the sheet, a pump price with no watts).

## Landed (all local, deterministic, stateless, no AI)

1. **Gold price** (`text_tool` action `gold_price`): "gold
   10 g, 22 karat, ₹7,000 per gram, making 12%, tax 3%" →
   metal ₹64,166.67 (karat/24 of the entered 24-karat rate),
   making ₹7,700, tax ₹2,156, total ₹74,022.67 — each part
   paise-rounded, total is the sum of the rounded parts.
   Karat above 24 refused plainly; making/tax optional in
   that order. Note: no live gold rate, stones/wastage/
   hallmark/buyback excluded, match the shop's bill breakup.
2. **Daily wage** (`daily_wage`): "wage ₹600 a day, 26 days,
   overtime 10 hours at ₹100 an hour, advance ₹2,000" →
   base ₹15,600 + overtime ₹1,000 − advance = ₹14,600 to
   pay. Advance above earnings refused with both figures.
   PF/ESI/tax/holidays excluded; no minimum wage stated —
   the note points at the state/agreement.
3. **Printing cost** (`printing_cost`): "print 120 pages,
   2 copies, ₹3 a page, binding ₹50 a copy" → 240 printed
   pages ₹720 + binding ₹100 = ₹820. Copies/binding
   optional. Note: pages are printed sides (duplex halves
   sheets, not sides); colour/paper/lamination only if in
   the entered rate.
4. **Milk bill** (`milk_bill`): "milk 1.5 litres a day,
   ₹62 per litre, 30 days, missed 2 days" → 28 days, 42
   litres, ₹2,604. ml form accepted (500 ml → 15 litres,
   ₹900). Missed days beyond the bill refused. Packet/
   delivery/extras/price changes excluded in the note.
5. **Sheet cutting** (`sheet_cut`, creative/home): "sheet
   8 ft x 4 ft, pieces 2 ft x 1.5 ft, need 10 pieces,
   ₹2,400 a sheet" → turned pieces fit 10 a sheet, 1 sheet,
   ₹2,400, waste share shown. Exact Fraction grid; ft/inch/
   cm/m mixed freely. ", keep grain direction" forbids
   turning (8 a sheet, 2 sheets). A piece bigger than the
   sheet either way is refused. Note: straight grid only,
   blade kerf/edge trim/defects/true measured size not
   taken off, offcuts may be usable.
6. **Yarn balls** (`yarn_balls`, creative): "yarn need
   850 m, 120 m a ball, ₹90 a ball" → 8 balls, 960 m,
   110 m left, ₹720. Note: pattern estimate, gauge/tension
   change real use, same dye lot, shop return rule.
7. **Pump fill time** (`pump_fill`): "pump 20 litres a
   minute, tank 1000 litres, from 25% to 100%, 750 W, ₹7
   per unit" → 750 litres, 37.5 minutes, 0.47 units,
   ₹3.28. Watts/price optional in that order; a price with
   no watts is refused. Falling or out-of-range levels
   refused. Note: real flow falls with height (head),
   pipes and voltage; percent is volume share as entered.
8. **Bus pass or tickets** (`bus_pass`): "bus ₹30 a trip,
   2 trips a day, 22 days, pass ₹900" → 44 trips, tickets
   ₹1,320, pass saves ₹420, break-even 30 trips; a dearer
   pass says tickets are cheaper, an equal one says so.
   Note: validity/routes/transfers are the operator's.

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) only.

## Evidence

- Failing-first: `tests/test_p34_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p34cre`): gold parts/refusals; wage
  overtime/advance + refusals; printing copies/binding +
  refusals; milk litres/ml/missed + refusals; sheet grid/
  grain/price + refusals; yarn balls/leftover + refusals;
  pump minutes/units/cost + refusals; bus pass saving/
  dearer pass + refusals; routes (all eight actions, unauth
  refused), agent enums/descriptions, password absent from
  the agent enum, UI labels.
- Neighbours: new + P33–P20 creative + P19/P18 everyday
  **118 passed** (isolated runner). Additions are in a lazy
  module (8 select options in life.js), so first-load does
  not grow.
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register through the real UI, Calendar
  everyday form ran all eight new actions with correct
  results shown (gold ₹74,022.67, wage ₹14,600, printing
  ₹820, milk ₹2,604, sheet ₹2,400, yarn ₹720, pump ₹3.28,
  bus saving ₹420), mobile 390px overflow 0, **9/9 checks,
  0 page errors**.
- Gates: node --check clean on the touched JS module,
  frontend modules **155/155** parse+link
  (`--experimental-vm-modules`), design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (1,329 routes / 111 modules / 184 tables / 155 JS /
  567 test files), ruff on touched backend + new test
  **188 = base 188** (no findings in added ranges; new test
  file itself clean).
- Extra edge probes (manual, same venv): 18-karat gold with
  "rs" spelling; paise wage ₹450.50; 100-copy printing;
  all-missed milk bill ₹0; inch pieces with grain + price
  (3 sheets); 1 m yarn need; pump watts without price;
  exactly-equal bus pass. Out-of-order options (grain
  before price, tax before making), trailing junk and
  400-day bus pass refused with the example.

## Honest leftovers

- Gold purity is karat/24 arithmetic on the entered rate;
  hallmark tolerance, stones and wastage are the shop's
  bill, not modelled.
- Daily wage is entered-days arithmetic; statutory
  deductions, paid leave and any minimum-wage question stay
  with the state notification and the agreement.
- Printing counts printed sides as entered; a shop that
  charges per sheet or per duplex side needs its own rate
  entered that way.
- Milk bill assumes one rate all month; mid-month price
  changes need two runs.
- Sheet cutting is a straight grid with no kerf/trim/
  defect allowance and no mixed-size nesting; measure the
  real sheet before cutting (note says so).
- Yarn length is the pattern's estimate; gauge swatching
  governs real use.
- Pump time is at the entered flow; head/pipe/voltage
  losses make real filling longer (note says so).
- Bus pass comparison counts only entered trips/days;
  validity and route coverage are the operator's rules.
- ARCHITECTURE.md test-file count (566 → 567, 561
  top-level) left for the coordinator at merge, per the
  batch rule not to edit it here.
