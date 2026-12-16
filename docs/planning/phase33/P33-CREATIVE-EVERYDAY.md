# P33-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p33-creative`, base `97e3c65b` (Phase 32 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 561 test files; ARCHITECTURE.md count updated).
DESIGN.md followed: plain labels first ("Slab bill", "Steel
rod weight", "Recharge cost a day"), no new visual language.
Approval rules preserved: `everyday_tool` stays read-only pure
compute. Password maker stays out of the agent tool (pinned
by test). All eight new tools are agent-exposed: each is pure
arithmetic on numbers the user enters, with the dose/strength
decision explicitly never taken (dilution, like the P31 field
tool).

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P32 record and earlier (rainwater/LPG/stairs/power bank/video
size/typing/rent rise/contact sheet; concrete/solar/appliance/
field/list total/numbers/music, drawing grid; unit price,
shop margin, cash, inverter, download, bricks, wallpaper,
halftone; print/fabric/knitting/garden/tempo/tank/mirror;
recipe, paint/tiles, travel, pay, tip/split, SRT/VTT,
passport photo, exact-paise money, fuel/electricity flat-rate/
marks+attendance, scan look, SIP/clock/fractions, units,
ratio/Roman, amount in words/percent, colour vision, pattern
tester, palettes/gradient, QR, money/date tools, photo ops).
Verified absent (searched `everyday.py`, `life.js`, plus the
wider backend/frontend for cgpa/slab bill/steel rod/plaster/
ev charging/recharge validity/grain quintal sale/dilution):
slab-wise bill, credit-weighted CGPA, steel rod weight,
plaster cement/sand, EV charging energy/time/cost, recharge
cost a day, grain sale by quintal, parts dilution mix.
Quintal existed only as a unit conversion and plaster only as
a bricks note. BMI/shoe-size style tables again not chosen
(health/brand-varying tables would need guessing), and CGPA
is deliberately not converted to a percentage (universities
convert differently). No medical or financial advice: every
slab, price, rate, ratio and deduction below is the user's
own entered number — Sangam does the arithmetic and refuses
plainly when the input needed for honesty is missing.

## Landed (all local, deterministic, stateless, no AI)

1. **Slab bill** (`text_tool` action `slab_bill`): "bill 250
   units, slabs 100 at ₹3, next 100 at ₹5, rest at ₹7, fixed
   ₹50" → 300 + 500 + 350 = ₹1,150 energy, total ₹1,200,
   each slab shown. Free first slab (₹0) and optional tax on
   energy+fixed supported; every part paise-rounded, total
   is the sum of the rounded parts. Zero units leaves only
   the fixed charge. Units running past the entered slabs
   with no "rest" slab are refused (add the slab from your
   bill), as are out-of-order fixed/tax and a slab after
   "rest". Subsidy/arrears/late fees excluded in the note;
   no tariff feed, none invented.
2. **CGPA** (`cgpa`): "cgpa 9 for 4 credits, 8 for 3
   credits, 10 for 2 credits" → 8.89 over 9 credits (exact
   Fraction maths). A failed subject's 0 points still count
   its credits. Grade points outside 0–10 refused. No
   percentage conversion — the note says universities differ
   and to use their own formula/rounding.
3. **Steel rod weight** (`steel_rod`): "steel rod 12 mm,
   length 12 m, 10 rods, ₹75 per kg" → 10.65 kg a rod,
   106.54 kg, ₹7,990.33 from the exact weight. Density
   7850 kg/m³ and nominal diameter stated; ribs/coating/
   tolerance and weighbridge settlement named. Diameter
   outside 2–100 mm refused; feet lengths accepted.
4. **Plaster cement & sand** (`plaster`): "plaster wall
   10 ft x 9 ft, thickness 12 mm, mix 1:4" → 8.36 m²,
   0.76 bags exact so 1 bag, 0.11 m³ sand; optional "both
   sides" doubles the area. Dry volume 1.33× wet and a
   50 kg bag as 0.035 m³ stated (same convention family as
   P31 concrete); mix ratio is the user's, never chosen.
   Thickness outside 5–50 mm refused; openings/wastage
   named as not taken off or added.
5. **EV charging** (`ev_charge`): "ev battery 40 kWh, from
   20% to 80%, charger 7 kW, efficiency 90%, ₹15 per unit"
   → 24 kWh into the battery, 26.67 units drawn, 3.81
   hours steady-rate, ₹400 exact. Charger/efficiency/price
   each optional in that order; without efficiency units are
   named before-losses. Charge taper near full, usable vs
   printed capacity and public-charger fees named; falling
   or out-of-range charge levels refused.
6. **Recharge cost a day** (`recharge`): "recharge ₹299,
   28 days, 1.5 GB a day" → ₹10.68 a day, 42 GB in all,
   ₹7.12 per GB; ", 56 GB total" form also accepted.
   Validity-counting and unused-data expiry named as the
   operator's rules; no plan feed.
7. **Grain sale** (`grain_sale`): "grain 12 quintal 35 kg,
   ₹2275 per quintal, deduction 2%, transport ₹500" →
   1,235 kg, gross ₹28,096.25, deduction ₹561.93 (half-up
   paise), net ₹27,034.32 — parts add up. Kg-only form
   accepted; kg part of 100+ refused plainly (write more
   quintals); deduction/transport exceeding the value
   refused. 1 quintal = 100 kg stated; moisture/mandi
   fees included only if entered.
8. **Mix dilution** (`dilution`): "mix 1 part concentrate
   with 9 parts water, make 5 litres" → 0.5 litres
   concentrate, 4.5 litres water; ml form gives ml amounts
   (125 ml + 375 ml). Ratio is copied from the product
   label — strength/dose never decided, label safety and
   never-mix-chemicals warning in the note.

Also fixed: `_plain_number(value, places)` formatted to 2
decimals regardless of `places`, so 3-decimal displays (the
electricity units line, dilution thirds 0.333/0.667) were
silently truncated; it now formats to the requested places.
Neighbour suite below covers the electricity path.

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) only.

## Evidence

- Failing-first: `tests/test_p33_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p33cre`): slab breakdown/free slab/tax/
  zero units + refusals; CGPA weighted/failed-subject +
  refusals; steel rod kg/cost + refusals; plaster bags/sand/
  both-sides + refusals; EV energy/time/cost/before-losses
  + refusals; recharge per-day/per-GB/total form + refusals;
  grain quintal/deduction/transport/kg form + refusals;
  dilution litres/ml + refusals; routes (all eight actions,
  unauth refused), agent enums/descriptions, password absent
  from the agent enum, UI labels.
- Neighbours: new + P32–P20 creative + P19/P18 everyday
  **109 passed** (isolated runner). Additions are in a lazy
  module (8 select options in life.js), so first-load does
  not grow.
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register + login, Calendar everyday form
  ran all eight new actions with correct results shown
  (slab total ₹1,200, CGPA 8.89, steel 106.54 kg, plaster
  1 bag, EV ₹400, recharge ₹10.68/day, grain net
  ₹27,034.32, dilution 0.5 litres), mobile 390px overflow
  0, **9/9 checks, 0 page errors**.
- Gates: node --check clean on the touched JS module,
  frontend modules **155/155** parse+link
  (`--experimental-vm-modules`), design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (1,329 routes / 111 modules / 184 tables / 155 JS /
  561 test files), ruff on touched backend + new test
  **188 = base 188** (no findings in added ranges; new test
  file itself clean).
- Extra edge probes (manual, same venv): 1,000,000-unit slab
  bill with tax → ₹7,612,578.75 parts adding up; semester
  CGPA 8.5/20 + 9.2/18 credits → 8.83; 16 mm × 40 ft rods;
  metric plaster 1:6; EV price-only (before-losses cost);
  365-day recharge; grain transport-only; dilution thirds
  shown 0.333/0.667 after the `_plain_number` fix.
  Out-of-order options (tax before fixed, price before rods,
  price before charger, transport before deduction) and
  huge/negative inputs refused with the example.

## Honest leftovers

- Slab bill is only as right as the slabs copied from the
  user's bill; subsidy slabs, arrears and bill rounding are
  not modelled.
- CGPA assumes a 0–10 grade-point scale and entered credits;
  a 4.0-scale transcript works arithmetically but the note's
  percentage warning is the guard, and backlog/repeat rules
  are the university's.
- Steel weight is nominal-diameter arithmetic; the
  weighbridge figure governs payment (note says so).
- Plaster uses the stated 1.33 dry factor and does not
  deduct doors/windows or add wastage.
- EV time is a steady-rate figure; taper, temperature and
  usable capacity make real charging longer (note says so).
- Recharge per-day/per-GB splits the entered price evenly;
  how the operator counts validity and expires data is not
  checked.
- Grain sale includes only the entered deduction/transport;
  mandi fees, moisture cuts and tax must be entered to count.
- Dilution is ratio arithmetic only; the label governs
  strength, safety and mixing, and Sangam never decides it.
