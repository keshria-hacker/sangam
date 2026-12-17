# P46-CREATIVE — creative/everyday depth, no-AI first (2026-12-17)

Branch `p46-creative`, base `4d7f0444` (Phase 45 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 649 test files by `count_docs_numbers.py` in
this worktree — coordinator reconciles the merged count;
RESUME head deliberately not edited in this batch). Plain
labels first ("Bamboo baskets", "Scrap sale", "Steel
utensils", "Kulfi batch"), no new visual language, options
added to the existing everyday select in the lazy Calendar
module so first load does not grow (probe-verified: life.js
not requested on first load). Approval rules preserved:
`everyday_tool` stays read-only pure compute. Password maker
stays out of the agent tool (pinned by test). All eight new
tools are agent-exposed: each is pure arithmetic on numbers
the user enters; every price, rate, count and percent figure
is the user's own entered one, never a recommended or live
one. Weak-laptop/no-money first: deterministic stdlib
arithmetic, no AI, no network, no new dependency.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P45 record and earlier (clay pots/notebooks/cycle repair/milk
packets/invitations/seed packets/vegetable crates/soap;
roti/chai/paneer/dung cakes/handloom/ration/cooler/dry
fruit; samosa/kite/leaf plates/broom/wicks/jute/metro/filter
candle; banana/papad/idli/panipuri/masala/rakhi/bangle/
mango; egg tray/tuition/coconut/rangoli/mehndi/agarbatti/
diya/sugarcane; water can/meter/mandi/garland/bead/banner/
nursery/screen printing; laundry/generator/tent/crochet/
pickle/tractor/flour mill/borewell; room rent/maid/tanker/
spray/poultry/tailor/biogas/chit; tiffin/coffee/resin/drip/
library/baggage/barcode/cron; newspaper/parking/cricket/SMS/
candle/baker/slow-motion/subnet; auto fare/parcel/catering/
fees/frame/timelapse/voiceover/chmod; gold/wage/printing/
milk/sheet-cut/yarn/pump/bus-pass; slab bill/CGPA/steel rod/
plaster/EV/recharge/grain/dilution; rainwater/LPG/stairs/
power bank/video size/typing/rent rise; concrete/solar/
appliance/field/list total/numbers/music; unit price, shop
margin, cash, inverter, download, bricks, wallpaper; print
size/fabric/knitting/garden/tempo/tank; recipe, paint/tiles,
travel incl. pace, pay, tip/split, SRT/VTT, exact-paise
money, fuel/electricity/marks+attendance, SIP/clock/
fractions, units, ratio/Roman, amount in words/percent,
colour incl. gradient steps, QR, money/date tools, photo
ops, speakable/transcript/subtitle voice prep, encode/hash/
regex code text).
Candidates checked and rejected as too close to existing
tools: photocopy/xerox bill (`printing_cost` already does
pages and binding), visiting cards (printing/invitation
shape), school uniform sets (`notebook_bundle` students ×
sets shape, `tailor_cloth` garments), plumber/electrician
visit (`cycle_repair` parts + labour shape), house painting
(`home` paint/tiles), plywood (`sheet_cut`), goat/fish feed
(`poultry_feed` shape), bulb/fan running cost (`appliance`/
`electricity`), honey jars / namkeen packing (`masala_packets`/
`dry_fruit_boxes` pack by weight), hostel mess bill
(`tiffin_bill`), DJ/sound hire (`tent_hire` shape).
Verified absent (searched `everyday.py`, `life.js`,
`feature_tools.py` for bamboo, scrap, raddi, utensil, kulfi,
mushroom, sapling, purifier and umbrella — all zero hits in
all three files).
Nearest neighbours checked and kept distinct: `broom_batch`/
`jute_bags` make goods from a weight/length (not baskets
from poles), `newspaper_bill` is a subscription (not scrap
sold by weight), `steel_rod` is construction rod weight (not
utensils bought by weight), `idli_plates`/`chai_cups` are
batter/milk servings (not kulfi from mix), `nursery_trays`/
`seed_packets` are trays/seeds (not mushroom bags at an
entered harvest), `garden` is a bed (not saplings with
guards at an entered survive rate), `filter_candle` is a
gravity candle over years (not purifier service visits and
filters), `shop` is generic margin/break-even (not umbrella
stock less damaged pieces). No medical, financial or safety
advice: every price, rate and percent is the user's own
entered number — Sangam does the arithmetic and refuses
plainly when honesty needs more (0 poles or 99 baskets a
pole, 0 kg or 999,999 kg of scrap paper, 0 kg or 99,999 kg
of utensils, mix that makes no kulfi, every mushroom kilo
spoilt, a survive rate above 100 or under one expected
survivor, 0 or 99 purifier visits a year, every umbrella
damaged). Things needing live or official data are refused
in plain words inside the tool itself: the scrap/steel/
umbrella tools state there is no live rate/price, the
mushroom tool states Sangam does not know what a bag will
give, the sapling tool states Sangam does not know the
species, soil or weather, and the purifier tool states
Sangam does not judge the plan or the water. One seam found
by the route test: the everyday route caps `action` at 16
characters, so the sapling action is `saplings` (label
"Sapling plantation" unchanged) — `sapling_plantation`
(18 chars) was rejected 422 before the rename.

## Landed (all local, deterministic, stateless, no AI)

1. **Bamboo baskets** (`text_tool` action `bamboo_baskets`,
   creative making): "bamboo baskets 20 poles, 2 baskets a
   pole, sell ₹180 each, cost ₹1500" → 40 baskets, ₹7,200
   if all sell, ₹5,700 over the cost entered (a cost above
   the sale value is shown plainly as short). Sell/cost
   optional in order; a missing one never fakes a margin.
   Note: splitting waste, binding, colour and unsold
   baskets are outside.
2. **Scrap sale** (`scrap_sale`, raddi): "scrap paper 45 kg
   at ₹14 per kg, plastic 8 kg at ₹10 per kg, iron 3 kg at
   ₹25 per kg" → paper ₹630, plastic ₹80, iron ₹75, ₹785
   in all, exact paise with parts summing to the total.
   Plastic/iron optional in order; a missing one never
   fakes an amount. Note: weighing differences and material
   not entered are outside; no live scrap rate.
3. **Steel utensils** (`steel_utensils`): "steel utensils
   12.5 kg at ₹450 per kg, making ₹800" → ₹5,625 by weight,
   ₹6,425 in all, ₹514 a kg. Making optional; without it
   no making figure is faked. Note: old-utensil exchange,
   polish and brand are outside; no live steel rate.
4. **Kulfi batch** (`kulfi_batch`, creative making): "kulfi
   4.8 litres mix, 80 ml a kulfi, sell ₹30 each, cost
   ₹600" → 60 kulfis, 0 ml left, ₹1,800 if all sell,
   ₹1,200 over the cost entered. Sell/cost optional in
   order. Note: sticks, freezing, melting and unsold
   kulfis are outside; no judgement of the kulfi itself.
5. **Mushroom bags** (`mushroom_bags`): "mushroom 40 bags,
   harvest 2 kg a bag, sell ₹180 per kg, spoilt 5 kg, cost
   ₹3600" → 80 kg, 75 kg sellable, ₹13,500 if all sells,
   ₹9,900 over the cost entered. Spoilt/cost optional in
   order; a loss is shown plainly as short. Note: spawn,
   room, packing and unsold mushrooms are outside; the
   harvest is only the entered figure worked out.
6. **Sapling plantation** (`saplings`): "saplings 200
   saplings at ₹40 each, guards ₹60 each, survive 80
   percent" → saplings ₹8,000, guards ₹12,000, ₹20,000 in
   all, about 160 live at the entered rate, ₹125 for each
   surviving one. Guards/survive optional in order. Note:
   digging, watering and fencing beyond the guards are
   outside; Sangam does not know species, soil or weather.
7. **Purifier service** (`purifier_service`): "purifier
   service 4 visits a year at ₹800 a visit, filters ₹2400
   a year" → visits ₹3,200 a year, ₹5,600 a year in all,
   ₹466.67 a month. Filters optional. Note: parts beyond
   the filters and plan terms are outside; Sangam does not
   judge the plan or the water.
8. **Umbrella stock** (`umbrella_stock`): "umbrellas 50
   umbrellas, cost ₹220 each, sell ₹350 each, damaged 3"
   → 47 sellable, ₹16,450 if all sellable sell, ₹5,450
   over the ₹11,000 cost. Damaged optional; a loss is shown
   plainly as short. Note: storage, season demand and
   unsold umbrellas beyond the damaged ones are outside;
   no live umbrella price.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p46_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p46c`): bamboo baskets margin and
  no-price honesty + refusals; scrap sale parts/total and
  paper-only exact paise + refusals; steel utensils making/
  per-kg and no-making honesty + refusals; kulfi batch
  leftover/margin and no-price honesty + refusals; mushroom
  bags spoilt/margin and no-spoilt honesty + refusals;
  saplings guards/survive/per-surviving and plain honesty +
  refusals; purifier service year/month exact paise and
  no-filters honesty + refusals; umbrella stock damaged/
  margin and no-damaged honesty + refusals; routes (all
  eight actions, unauth refused), agent enums/descriptions,
  password absent from the agent enum, UI labels. The route
  test caught the 16-character action cap (`saplings`
  rename above) — first neighbour run 166 passed / 1
  failed on exactly that, green after the rename.
- Neighbours: new + P45–P30 creative + P18/P19 everyday
  **167 passed** (isolated runner; P45's same set was 158,
  +9 new).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/p46c-probe`, no provider): welcome → Begin →
  sign in through the real UI, command palette (Ctrl+P) →
  Open Calendar → everyday form ran all eight new actions
  with correct results shown (bamboo 40 baskets, scrap ₹785
  in all, steel utensils ₹6,425 in all, kulfi 60, mushroom
  ₹13,500, saplings about 160 live, purifier ₹466.67 a
  month, umbrellas 47 sellable), mobile 390px overflow 0
  and scrap re-run, **12/12 checks, 0 page errors** desktop
  and mobile. life.js was not requested on first load.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (649 test
  files), ruff on touched backend + new test **188 = base
  188** (new test file itself clean).
- Extra edge probes (manual, same venv): bamboo 13 poles ×
  3 at ₹175.50 (39 baskets, ₹2,155.50 short); scrap 33.33 kg
  paper at ₹14.25 + 7.5 kg plastic at ₹9.50 (₹474.95 +
  ₹71.25 = ₹546.20 exact); steel 7.25 kg at ₹512.75 +
  ₹650.50 making (₹4,367.94, ₹602.47 a kg); kulfi 7.5
  litres at 90 ml (83 kulfis, 30 ml left); mushroom 25 ×
  1.75 kg spoilt 3.25 kg (40.5 kg sellable, ₹8,505);
  saplings 333 at ₹42.50/₹55 survive 72.5% (₹32,467.50,
  about 241.43 live, ₹134.48 each); purifier 3 × ₹750.50 +
  ₹1,999 filters (₹4,250.50 a year, ₹354.21 a month);
  umbrellas 37 at ₹199.99/₹299 damaged 2 (₹7,399.63 cost,
  ₹3,065.37 over); zero price/rate/mix, plastic-before-paper
  scrap, out-of-order mushroom spoilt/cost, survive 0% and
  damaged-above-stock all refused plainly.

## Honest leftovers

- Bamboo baskets assumes every pole gives the same entered
  baskets; pole quality, splitting waste and binding are
  outside the entered cost.
- Scrap sale covers paper/plastic/iron in that order only;
  other materials (glass, copper, e-waste) and weighing
  differences are outside, and rates are the buyer's
  entered ones.
- Steel utensils works out the entered weight and rate
  only; grade, brand, polish and old-utensil exchange value
  are outside.
- Kulfi batch counts mix volume only; recipe, freezing
  loss, sticks and melting are outside the entered cost,
  and no taste or quality claim is made.
- Mushroom bags works out the entered harvest a bag only;
  real yield depends on spawn, room and season, and the
  expected harvest can be fractional before rounding to 2
  places for display.
- Sapling plantation assumes one guard a sapling at the
  entered rate; digging, watering, fencing and species
  choice are outside, and the live count is only the
  entered survive rate worked out.
- Purifier service adds the entered visits and filters
  only; parts beyond filters, water quality and whether a
  plan is worth it are not judged.
- Umbrella stock assumes one cost and one sell price;
  mixed sizes, season demand and storage are outside.
- ARCHITECTURE.md test-file count not edited in this batch
  (649 by `count_docs_numbers.py` in this worktree); the
  coordinator reconciles the merged Phase 46 count across
  parallel batches.
