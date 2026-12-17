# P45-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-17)

Branch `p45-creative`, base `3a724e71` (Phase 44 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 643 test files by `count_docs_numbers.py` in
this worktree — coordinator reconciles the merged count;
RESUME head deliberately not edited in this batch). Plain
labels first ("Clay pots", "Notebook bundle", "Cycle repair",
"Milk packets"), no new visual language, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow (probe-verified: life.js not requested on
first load). Approval rules preserved: `everyday_tool` stays
read-only pure compute. Password maker stays out of the agent
tool (pinned by test). All eight new tools are agent-exposed:
each is pure arithmetic on numbers the user enters; every
price, rate, count and percent figure is the user's own
entered one, never a recommended or live one.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P44 record and earlier (roti/chai/paneer/dung cakes/handloom/
ration/cooler/dry fruit; samosa/kite/leaf plates/broom/wicks/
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
Candidates checked and rejected as too close to existing
tools: uniform stitching (`tailor_cloth` already does cloth +
stitching cost a garment), hostel mess bill (`tiffin_bill`
already does days × meals less skipped), fertilizer bags
(`field` already does kg per acre into bags), water-can
delivery (`water_can` already does cans a month + deposit),
flower garland / agarbatti / bus pass / LPG cylinder (all
already present). Verified absent (searched `everyday.py`,
`life.js`, `feature_tools.py` for clay pot, matka, notebook,
cycle repair, bicycle, milk packet, invitation, seed packet,
vegetable crate and soap — all zero hits in all three files).
Nearest neighbours checked and kept distinct: `diya_batch` is
small lamps from a count (not pots from a weight of clay),
`fees_instalments` splits a fee (not notebooks/pens a
student), `milk_bill` is litres at a per-litre rate (not
packets a day at a packet price), `printing_cost` is pages
and binding (not cards with envelopes and delivery), `field`
is seed/fertiliser kg per acre (not seeds in packets at an
entered sprout rate), `mango_crate` is a sale less spoilt kg
(not crates bought a crate and sold a kilo with margin),
`masala_packets`/`dry_fruit_boxes` pack food by weight (not
soap bars from base). No medical, financial or safety advice:
every price, rate and percent is the user's own entered
number — Sangam does the arithmetic and refuses plainly when
honesty needs more (clay that makes no pot, 0 students or 99
notebooks a student, a 110% discount, missed days leaving no
day taken, 0 cards, a sprout rate above 100 or under one
expected sprout, every kilo spoilt, base that makes no bar).
Things needing live or official data are refused in plain
words inside the tool itself: the cycle tool states Sangam
does not know a fair repair charge, the milk/vegetable tools
state there is no live price/rate, and the seed tool states
Sangam does not know the user's seed, soil or weather.

## Landed (all local, deterministic, stateless, no AI)

1. **Clay pots** (`text_tool` action `clay_pot_batch`,
   creative making): "clay pots 100 kg clay, 4 kg clay a
   pot, sell ₹250 each, cost ₹8000" → 25 pots, 0 kg left,
   ₹6,250 if all sell, ₹1,750 short of the cost entered
   (a cost above the sale value is shown plainly as short).
   Sell/cost optional in order; a missing one never fakes a
   margin. Note: drying/firing loss, breakage and unsold
   pots are outside.
2. **Notebook bundle** (`notebook_bundle`): "notebooks 40
   students, 6 notebooks a student at ₹45 each, pens 2 a
   student at ₹10 each" → 240 notebooks ₹10,800, 80 pens
   ₹800, ₹11,600 in all, ₹290 a student, exact paise with
   parts summing to the total. Pens optional; without them
   no pen figure is faked. Note: covers, labels and other
   stationery are outside.
3. **Cycle repair** (`cycle_repair`): "cycle repair parts
   ₹450, labour ₹200, discount 10 percent" → ₹650 before
   discount, ₹65 discount, ₹585 to pay. Discount optional.
   Note: tax, pickup and extra work found later are outside;
   Sangam does not know a fair repair charge.
4. **Milk packets** (`milk_packets`): "milk packets 2 a
   day, 500 ml a packet, ₹30 a packet, 30 days, missed 2
   days" → 56 packets over 28 days, 28 litres, ₹1,680 in
   all, ₹60 a day. Missed days optional. Note: delivery and
   extras are outside; no live packet price.
5. **Invitation cards** (`invitation_cards`): "invitations
   500 cards at ₹25 a card, envelopes ₹5 each, delivery
   ₹400" → cards ₹12,500, envelopes ₹2,500, delivery ₹400,
   ₹15,400 in all, ₹30.80 a card. Envelopes/delivery
   optional in order. Note: design, inserts, sweets and
   posting are outside.
6. **Seed packets** (`seed_packets`): "seed packets 20
   packets, 400 seeds a packet, sprout 75 percent, cost
   ₹60 a packet" → 8,000 seeds, about 6,000 sprout at the
   entered rate, ₹1,200 in all, ₹200 for every 1,000
   sprouted. Cost optional. Note: Sangam does not know the
   seed, soil or weather — the sprout count is only the
   entered rate worked out.
7. **Vegetable crates** (`vegetable_crates`): "vegetables
   20 crates, 15 kg a crate, cost ₹600 a crate, sell ₹60
   per kg, spoilt 10 kg" → 300 kg, 290 kg sellable,
   ₹17,400 if all sells, ₹5,400 over the ₹12,000 crate
   cost. Spoilt optional; a loss is shown plainly as short.
   Note: transport, stall fees, crate weight and unsold
   vegetables are outside; no live vegetable rate.
8. **Soap bars** (`soap_bars`, creative making): "soap 5 kg
   base, 100 g a bar, sell ₹60 a bar, cost ₹1200" → 50
   bars, 0 g left, ₹3,000 if all sell, ₹1,800 over the
   cost entered. Sell/cost optional in order. Note:
   fragrance, colour, moulds, wrapping and unsold bars are
   outside; no judgement of the soap itself.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p45_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p45cre`): clay pots short-of-cost margin
  and leftover/no-price + refusals; notebook bundle exact
  total/a-student and no-pens honesty + refusals; cycle
  repair discount and no-discount + refusals; milk packets
  missed-days/litres and no-missed honesty + refusals;
  invitation cards parts/a-card and cards-only honesty +
  refusals; seed packets sprout/cost-per-1000 and no-cost
  honesty + refusals; vegetable crates spoilt/margin and
  loss-shown-short + refusals; soap bars margin and
  leftover/no-price + refusals; routes (all eight actions,
  unauth refused), agent enums/descriptions, password
  absent from the agent enum, UI labels.
- Neighbours: new + P44–P30 creative + P18/P19 everyday
  **158 passed** (isolated runner; P44's same set was 149,
  +9 new).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/p45cre-probe`, no provider): welcome → Begin →
  create account through the real UI, command palette
  (Ctrl+P) → Open Calendar → everyday form ran all eight new
  actions with correct results shown (clay pots 25/₹1,750
  short, notebooks ₹11,600 in all, cycle repair ₹585 to pay,
  milk packets 56, invitations ₹15,400 in all, seed packets
  6,000 sprout, vegetables ₹5,400 over, soap 50 bars),
  mobile 390px overflow 0 and notebook re-run, **13/13
  checks, 0 page errors** desktop and mobile. life.js was
  not requested on first load.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (643 test
  files), ruff on touched backend + new test **188 = base
  188** (new test file itself clean).
- Extra edge probes (manual, same venv): clay 137.5 kg at
  4.5 kg a pot (30 pots, 2.5 kg left, ₹735 short); notebooks
  37 students at ₹42.75/₹9.50 (₹11,072.25 + ₹1,054.50 =
  ₹12,126.75 exact); cycle parts ₹1,250.50 + labour ₹350
  less 7.5% (discount ₹120.04 half-up, ₹1,480.46 to pay,
  parts sum to total); milk 3 × 450 ml at ₹28.50, 31 days
  missed 4 (81 packets, 36.45 litres, ₹2,308.50);
  invitations 750 at ₹18.75/₹4.50 + ₹650 delivery
  (₹18,087.50, ₹24.12 a card); seed 12 × 333 at 66.5%
  (3,996 seeds, 2,657.34 expected, ₹205.47 per 1,000);
  vegetables 17 × 12.5 kg, spoilt 6.25 kg (206.25 kg
  sellable, ₹9,796.88 sale, ₹442.63 over); soap 7.5 kg at
  90 g (83 bars, 30 g left); zero clay/price/discount/
  packets/sprout/base, out-of-order invitation parts and
  spoilt-above-total all refused plainly.

## Honest leftovers

- Clay pots counts clay weight only; shrinkage, firing loss
  and breakage are outside the entered cost, and no pot
  size or quality claim is made.
- Notebook bundle assumes every student gets the same
  counts; sizes, page counts and cover quality are the
  shop's own entered prices.
- Cycle repair adds the entered parts/labour only; it does
  not judge whether a charge is fair and knows no shop rate.
- Milk packets assumes the same packets every taken day;
  extra packets, curd and delivery are outside, and the
  packet price is the entered one.
- Invitation cards assumes one envelope a card at the
  entered rate; design, inserts and posting are outside.
- Seed packets works out the entered sprout percent only;
  real sprouting depends on seed, soil and weather, and the
  expected count can be fractional before rounding to 2
  places for display.
- Vegetable crates assumes one kg-a-crate and one sell
  price; mixed vegetables, daily price movement and stall
  costs are outside.
- Soap bars assumes one grams-a-bar count; curing loss,
  fragrance/colour cost and wrapping are outside the
  entered cost, and no skin or quality claim is made.
- ARCHITECTURE.md test-file count not edited in this batch
  (643 by `count_docs_numbers.py` in this worktree); the
  coordinator reconciles the merged Phase 45 count across
  parallel batches.
