# P44-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-17)

Branch `p44-creative`, base `55209769` (Phase 43 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 637 test files by `count_docs_numbers.py` in
this worktree — coordinator reconciles the merged count;
RESUME head deliberately not edited in this batch). Plain
labels first ("Roti batch", "Chai cups", "Paneer batch",
"Ration kit"), no new visual language, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow (probe-verified: life.js not requested on
first load). Approval rules preserved: `everyday_tool` stays
read-only pure compute. Password maker stays out of the agent
tool (pinned by test). All eight new tools are agent-exposed:
each is pure arithmetic on numbers the user enters; every
price, yield, quantity and grams/ml/metres figure is the
user's own entered one, never a recommended or live one.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P43 record and earlier (samosa/kite/leaf plates/broom/wicks/
jute/metro/filter candle; banana/papad/idli/panipuri/masala/
rakhi/bangle/mango; egg tray/tuition/coconut/rangoli/mehndi/
agarbatti/diya/sugarcane; water can/meter/mandi/garland/bead/
banner/nursery/screen printing; laundry/generator/tent/
crochet/pickle/tractor/flour mill/borewell; room rent/maid/
tanker/spray/poultry/tailor/biogas/chit; tiffin/coffee/resin/
drip/library/baggage/barcode/cron; newspaper/parking/cricket/
SMS/candle/baker/slow-motion/subnet; auto fare/parcel/
catering/fees/frame/timelapse/voiceover/chmod; gold/wage/
printing/milk/sheet-cut/yarn/pump/bus-pass; slab bill/CGPA/
steel/plaster/EV/recharge/grain/dilution; rainwater/LPG/
stairs/power bank/video size/typing/rent rise; concrete/
solar/appliance/field/list total/numbers/music; unit price,
shop margin, cash, inverter, download, bricks, wallpaper;
print size/fabric/knitting/garden/tempo/tank; recipe, paint/
tiles, travel incl. pace, pay, tip/split, SRT/VTT, exact-paise
money, fuel/electricity/marks+attendance, SIP/clock/fractions,
units, ratio/Roman, amount in words/percent, colour incl.
gradient steps, QR, money/date tools, photo ops, speakable/
transcript/subtitle voice prep, encode/hash/regex code text).
Verified absent (searched `everyday.py`, `life.js`,
`feature_tools.py` for roti, chapati, paneer, dung cake,
upla, handloom, saree, dry fruit — all zero hits in all three
files; chai, ration, cooler and atta appear only as
substrings or unrelated words — chain/duration, colour
warmer/cooler, code fence — with no such tool). Nearest
neighbours checked and kept distinct: `samosa_batch` is dough
into samosas (not flour into rotis), `sugarcane_juice` is
juice glasses (not milk into chai cups), `milk_bill` is a
bill (not milk into paneer at an entered yield),
`biogas_yield` is gas from dung (not dung into cakes into
packs), `jute_bags`/`tailor_cloth` are cloth into bags/
garments (not cloth into sarees), `grain_sale` is a sale
(not a household ration kit), `tank`/`pump_fill` are tank
litres and fill time (not cooler use and refills),
`masala_packets` pack by weight (not dry fruit into gift
boxes). No medical, financial or safety advice: every price,
yield and rate is the user's own entered number — Sangam does
the arithmetic and refuses plainly when honesty needs more
(flour that makes no roti, a 5 kg roti, milk that makes no
cup, a yield above a kilo a litre, dung that fills no pack,
cloth that makes no saree, 0 people or 99 kg a person, a
0-litre tank or a 9,999-hour run, dry fruit that fills no
box). Things needing live or official data are refused in
plain words inside the tool itself: the ration tool states
Sangam does not know any card, state or entitlement rule and
has no live ration price, and the paneer/cooler tools state
Sangam does not know the user's yield or use rate.

## Landed (all local, deterministic, stateless, no AI)

1. **Roti batch** (`text_tool` action `roti_batch`,
   creative making): "roti 5 kg flour, 40 g flour a roti,
   sell ₹10 each, cost ₹300" → 125 rotis, 0 g left, ₹1,250
   if all sell, ₹950 over the cost entered. Sell/cost
   optional in order; a missing one never fakes a margin,
   and a cost above the sale value is shown plainly as
   short. Note: water, rolling loss, fuel and unsold rotis
   are outside.
2. **Chai cups** (`chai_cups`): "chai 10 litres milk, 100
   ml milk a cup, sell ₹20 a cup, cost ₹900" → 100 cups,
   0 ml left, ₹2,000 if all sell, ₹1,100 over the cost
   entered. Sell/cost optional in order. Note: tea, sugar,
   water, fuel and unsold cups are outside.
3. **Paneer batch** (`paneer_batch`, creative making):
   "paneer 20 litres milk, yield 180 g per litre, sell
   ₹400 per kg, cost ₹1200" → 3.6 kg of paneer, ₹1,440 if
   all sells, ₹240 over the cost entered. Sell/cost
   optional in order; the yield is the maker's own entered
   figure. Note: whey, pressing loss, chilling and unsold
   paneer are outside.
4. **Dung cakes** (`dung_cakes`, creative making): "dung
   cakes 50 kg dung, 500 g a cake, 10 cakes a pack, sell
   ₹100 a pack" → 100 cakes, 10 packs, 0 cakes and 0 g
   left, ₹1,000 if all sell. Sell price optional. Two
   stages, both leftovers shown. Note: drying loss, straw
   or husk mixed in and unsold packs are outside.
5. **Handloom sarees** (`handloom_sarees`, creative
   making): "handloom 60 metres cloth, 6 metres a saree,
   sell ₹2500 each, cost ₹18000" → 10 sarees, 0 metres
   left, ₹25,000 if all sell, ₹7,000 over the cost
   entered. Sell/cost optional in order. Note: loom time,
   dye, borders and unsold sarees are outside.
6. **Ration kit** (`ration_kit`): "ration 5 people, rice
   5 kg a person at ₹3 per kg, wheat 2 kg a person at ₹2
   per kg" → 25 kg of rice ₹75, 10 kg of wheat ₹20, ₹95
   in all, exact paise with parts summing to the total.
   Wheat optional; without it no wheat figure is faked.
   Note: Sangam does not know any card, state or
   entitlement rule and has no live ration price.
7. **Cooler water** (`cooler_water`): "cooler tank 40
   litres, uses 5 litres an hour, run 12 hours" → 60
   litres used, 2 tanks, 1 refill, 20 litres left in the
   last tank, one tank lasts 8 hours. Note: pads, pump,
   leaks and how cool the room gets are outside — Sangam
   does not know the cooler's use rate.
8. **Dry-fruit boxes** (`dry_fruit_boxes`, creative
   making): "dry fruit 10 kg, 250 g a box, sell ₹600 a
   box, cost ₹4500" → 40 boxes, 0 g left, ₹24,000 if all
   sell, ₹19,500 over the cost entered. Sell/cost optional
   in order. Note: the mix, boxes, ribbon and unsold boxes
   are outside; no freshness or quality judgement.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p44_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p44cre`): roti flour/margin and
  leftover/no-price + refusals; chai cups/margin and
  leftover/no-price + refusals; paneer yield/margin and
  no-price + refusals; dung cakes two-stage packs/
  leftovers and no-price + refusals; handloom cloth/margin
  and leftover/no-price + refusals; ration rice+wheat
  exact total, rice-only honesty + refusals; cooler
  used/tanks/refills/leftover/hours-a-tank, short run with
  no refill + refusals; dry-fruit boxes/margin and
  leftover/no-price + refusals; routes (all eight actions,
  unauth refused), agent enums/descriptions, password
  absent from the agent enum, UI labels.
- Neighbours: new + P43–P30 creative + P18/P19 everyday
  **149 passed** (isolated runner; P43's same set was 140,
  +9 new).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/p44cre-probe`, no provider): welcome → Begin →
  create account through the real UI, command palette
  (Ctrl+P) → Open Calendar → everyday form ran all eight new
  actions with correct results shown (roti 125/₹950 over,
  chai 100 cups, paneer 3.6 kg/₹1,440, dung cakes 100/10
  packs, handloom 10 sarees, ration ₹95 in all, cooler 60
  litres/1 refill, dry fruit 40 boxes), mobile 390px
  overflow 0 and ration re-run, **14/14 checks, 0 page
  errors** desktop and mobile. life.js was not requested on
  first load. (Cold server: palette took a few Ctrl+P
  retries while first provider/model calls completed —
  probe-only timing, no product change.)
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (637 test
  files), ruff on touched backend + new test **188 = base
  188** (new test file itself clean).
- Extra edge probes (manual, same venv): roti 7.5 kg at
  45 g (166 rotis, 30 g left, cost above sale shown as
  ₹172 short); chai 3.5 litres at 90 ml (38 cups, 80 ml
  left); paneer 33 litres at 165 g/litre (5.45 kg shown,
  sale ₹2,286.90 from the exact 5.445 kg); dung cakes
  37 kg at 650 g into 8-packs (56 cakes, 7 packs, 600 g
  left); handloom 47 m at 6.5 m (7 sarees, 1.5 m left);
  ration 6 people at ₹3.25/₹2.10 (₹87.75 + ₹18.90 =
  ₹106.65 exact); cooler 55-litre tank at 6.5 litres an
  hour for 9.5 hours (61.75 litres, 1 refill, 48.25 left,
  8.46 hours a tank); dry fruit 7.5 kg at 400 g (18 boxes,
  300 g left); zero flour/milk/yield/price/use-rate/metres
  all refused plainly.

## Honest leftovers

- Roti batch counts flour only; water weight, rolling loss
  and puffing are outside the entered cost, and no taste
  or size claim is made.
- Chai cups counts milk only at the entered ml a cup; tea
  strength, sugar and water are the stall's own recipe.
- Paneer batch takes the entered yield as given; milk
  quality, pressing and whey value are not modelled, and
  the shown kg is rounded to 2 places while money uses the
  exact weight.
- Dung cakes assumes the entered grams a cake; drying
  shrinkage and anything mixed in are outside.
- Handloom sarees is cloth length only — cloth width,
  warp/weft split, borders and loom time are the weaver's
  own entered metres-a-saree or outside; no layout is
  optimised.
- Ration kit takes the entered quantities and prices as
  agreed; it does not know any state's entitlement, card
  type or shop price, and says so. Only rice and wheat are
  modelled — sugar, dal, oil etc. are not.
- Cooler water takes the entered use rate as given; it
  makes no cooling claim and does not know any cooler's
  real use rate.
- Dry-fruit boxes assumes one grams-a-box count; mix
  proportions and breakage are outside, and no freshness
  or quality judgement is made.
- ARCHITECTURE.md test-file count not edited in this batch
  (637 by `count_docs_numbers.py` in this worktree); the
  coordinator reconciles the merged Phase 44 count across
  parallel batches.
