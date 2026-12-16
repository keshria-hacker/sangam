# P38-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p38-creative`, base `b960da7f` (Phase 37 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 591 test files / 585 top-level in this
worktree — coordinator reconciles the merged count).
DESIGN.md followed: plain labels first ("Room rent split",
"Maid/cook wage", "Water tanker", "Chit fund"), no new
visual language, no duplicate title bar, options added to
the existing everyday select in the lazy Calendar module so
first load does not grow. Approval rules preserved:
`everyday_tool` stays read-only pure compute. Password maker
stays out of the agent tool (pinned by test). All eight new
tools are agent-exposed: each is pure arithmetic on numbers
the user enters; spray dose and biogas yield are the user's
own entered figures, never recommended ones.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P37 record and earlier (tiffin/coffee/resin/drip/library/
baggage/barcode/cron; newspaper/parking/cricket/SMS/candle/
baker/slow-motion/subnet; auto fare/parcel/catering/fees/
frame/timelapse/voiceover/chmod; gold/wage/printing/milk/
sheet-cut/yarn/pump/bus-pass; slab bill/CGPA/steel/plaster/
EV/recharge/grain/dilution; rainwater/LPG/stairs/power
bank/video size/typing/rent rise; concrete/solar/appliance/
field/list total/numbers/music; unit price, shop margin,
cash, inverter, download, bricks, wallpaper; print size/
fabric/knitting/garden/tempo/tank; recipe, paint/tiles,
travel incl. pace, pay, tip/split, SRT/VTT, exact-paise
money, fuel/electricity/marks+attendance, SIP/clock/
fractions, units, ratio/Roman, amount in words/percent,
colour incl. gradient steps, QR, money/date tools, photo
ops, speakable/transcript/subtitle voice prep, encode/hash/
regex code text). Nearest neighbours checked and kept
distinct: `daily_wage` is day-rate pay (not monthly
pro-rata), `split_expense` is who-owes-whom (not day-weighted
rent), `dilution` is parts (not a label dose per litre),
`fabric` is curtains (not garment cloth), `field` is seed/
fertiliser per acre (not feed or spray tanks). Verified
absent (searched `everyday.py` for room-rent day split,
maid/cook, tanker, spray dose, poultry, tailor, biogas,
chit): all eight below. No medical, financial or safety
advice: every price, dose and yield is the user's own
entered number — Sangam does the arithmetic and refuses
plainly when honesty needs more (absent days above working
days, a dose or yield that looks like a typing slip, an
auction discount as large as the whole chit, one person
"split").

## Landed (all local, deterministic, stateless, no AI)

1. **Room rent split** (`text_tool` action
   `room_rent_split`): "room rent ₹9000, stayed 30, 20, 10
   days" → ₹4,500 / ₹3,000 / ₹1,500 by person-days.
   Largest-remainder paise: ₹10,000 over 1, 1, 1 days →
   3,333.34 + 3,333.33 + 3,333.33, adding back exactly.
   Note: deposit, food, electricity and guests are the
   flatmates' own agreement.
2. **Maid/cook wage** (`maid_wage`): "maid ₹4000 a month,
   26 working days, absent 3 days" → ₹153.85 a day, less
   ₹461.54, to pay ₹3,538.46; payable + deduction = wage
   exactly. "cook" accepted too; absent optional. Note:
   paid leave, festival bonus and the agreement govern;
   no minimum wage is stated.
3. **Water tanker** (`water_tanker`): "tanker 5000 litres
   at ₹800, need 12000 litres" → 3 tankers, 15,000 litres,
   3,000 spare, ₹2,400. Note: actual delivered quantity
   and quality are the seller's side — check the level.
4. **Spray mix** (`spray_mix`): "spray tank 15 litres,
   dose 2 ml per litre, spray 200 litres" → 400 ml in all,
   30 ml a full tank, 14 tanks; gram doses also accepted.
   A dose above 1,000 ml (or 500 g) per litre refused as
   a typing slip. Note: label dose, crop, safety steps
   and harvest waiting period govern; Sangam recommends
   no dose or chemical.
5. **Poultry feed** (`poultry_feed`): "poultry 500 birds,
   110 g feed a bird a day, 30 days, bag 50 kg at ₹1800"
   → 55 kg a day, 1,650 kg, 33 bags, ₹59,400. Bag/price
   optional in order; a missing price never fakes a
   total. Note: breed/age feed chart, wastage and
   mortality not modelled.
6. **Tailor cloth** (`tailor_cloth`, creative making):
   "tailor 4 kurtas, 2.5 m cloth each, cloth ₹180 per
   metre, stitching ₹600 each" → 10 m, ₹1,800 + ₹2,400 =
   ₹4,200. Prices optional in order. Note: shrinkage,
   pattern, lining and the tailor's measure govern.
7. **Biogas** (`biogas_yield`): "biogas 40 kg dung a day,
   yield 0.04 cubic metres per kg, stove 0.45 cubic
   metres an hour" → 1.6 cubic metres a day, about 3.56
   stove hours. Stove optional; a yield above 1 cubic
   metre per kg refused as a slip. Note: feed, water,
   temperature and plant condition govern real gas; gas
   safety is not approved here.
8. **Chit fund** (`chit_fund`): "chit ₹100000, 20 members,
   auction discount ₹18000" → instalment ₹5,000, winner
   receives ₹82,000, dividend ₹900 a member, pay ₹4,100
   this month. Discount at/above the pot refused. Note:
   organiser commission and group rules not included,
   match the passbook; Sangam does not judge whether a
   chit is safe or registered.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p38_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/s38cre`): rent day-split + paise-exact
  odd split + refusals; maid/cook pro-rata, full month,
  all-absent + refusals; tanker count/spare/exact +
  refusals; spray ml/g, per-tank, tank count + refusals;
  poultry bags/cost and amounts-only + refusals; tailor
  cloth/stitching and cloth-only + refusals; biogas gas/
  stove hours + refusals; chit instalment/winner/dividend
  + refusals; routes (all eight actions, unauth refused),
  agent enums/descriptions, password absent from the agent
  enum, UI labels.
- Neighbours: new + P37–P30 creative **81 passed**
  (isolated runner).
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register through the real UI, command
  palette (Ctrl+P) → Calendar everyday form ran all eight
  new actions with correct results shown (rent ₹4,500,
  maid ₹3,538.46, tanker ₹2,400, spray 400 ml, poultry
  ₹59,400, tailor ₹4,200, biogas 1.6 cubic metres, chit
  pay ₹4,100), mobile 390px overflow 0, **14/14 checks,
  0 page errors**. life.js was not requested on first
  load in the probe.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (1,329
  endpoint rows / 111 modules / 184 tables / 155 JS / 591
  test files in this worktree), ruff on touched backend +
  new test **188 = base 188** (new test file itself clean).
- Extra edge probes (manual, same venv): equal-stay rent
  with "rs 7,500"; maid ₹3,333/26 days one absent
  (₹3,204.81); tanker exactly covering the need; spray
  0.5 ml dose, one tank; poultry bag without price (bags
  shown, no total faked); tailor saree stitching-only
  (cloth shown, no total faked); biogas 0.036 yield;
  chit with ₹0 discount; zero-days rent, over-pot chit
  discount and 600 g spray dose all refused plainly.

## Honest leftovers

- Room rent split follows entered days only; deposit,
  food, electricity, guests and mid-month join/leave
  dates are the flatmates' agreement, not modelled.
- Maid/cook wage is monthly pro-rata on entered days;
  paid leave, bonuses and any minimum wage stay outside.
- Water tanker assumes the entered size actually arrives;
  quantity/quality checking stays with the buyer.
- Spray mix is arithmetic on the entered label dose; it
  recommends no chemical or dose and models no crop,
  safety or waiting-period rule.
- Poultry feed assumes entered grams every day; breed/
  age charts, wastage and mortality are not modelled.
- Tailor cloth assumes entered metres a garment;
  shrinkage, pattern matching and lining are extra.
- Biogas assumes the entered yield holds; real output
  and gas safety are the plant's own instructions.
- Chit fund excludes organiser commission, late fees and
  group rules, and never judges safety or registration.
- ARCHITECTURE.md test-file count updated in this worktree
  (591, 585 top-level); the coordinator reconciles the
  merged Phase 38 count across parallel batches.
