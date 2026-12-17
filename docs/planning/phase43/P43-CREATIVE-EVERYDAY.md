# P43-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-17)

Branch `p43-creative`, base `155e4657` (Phase 42 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 631 test files by `count_docs_numbers.py` in
this worktree — coordinator reconciles the merged count;
RESUME head deliberately not edited in this batch). Plain
labels first ("Samosa batch", "Kite batch", "Leaf plates",
"Metro card"), no new visual language, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow (probe-verified: life.js not requested on
first load). Approval rules preserved: `everyday_tool` stays
read-only pure compute. Password maker stays out of the agent
tool (pinned by test). All eight new tools are agent-exposed:
each is pure arithmetic on numbers the user enters; every
price, fare, pack size and grams/metres figure is the user's
own entered one, never a recommended or live one.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P42 record and earlier (banana/papad/idli/panipuri/masala/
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
`feature_tools.py` for samosa, kite, leaf plate, pattal, broom,
jhadu, jute, metro, filter candle — all zero hits in all three
files; wick appears once only inside the `candle_batch` note,
no wick tool). Nearest neighbours checked and kept distinct:
`idli_plates` is batter into plates (not dough into samosas),
`masala_packets`/`papad_packs` pack by weight/count (not
sheets into kites, leaves into plates, or cotton into wicks
into packs), `tailor_cloth` is garments plus stitching (not
cloth length into bags), `bus_pass` is pass-vs-tickets (not a
card balance into trips), `recharge` is cost a day and
`water_can` is refills a month (not a candle's cost over
years). No medical, financial or safety advice: every price,
fare and rate is the user's own entered number — Sangam does
the arithmetic and refuses plainly when honesty needs more
(dough that makes no samosa, a 5 kg samosa, 500 kites a sheet,
leaves that make no plate, grass that makes no broom, cotton
that fills no pack, cloth that makes no bag, a balance that
covers no trip, a candle lasting 0 or 90 months). Things
needing live data are refused in plain words inside the tool
itself: the metro tool states Sangam has no live fare, and
the filter tool states it does not say when a candle should
be changed.

## Landed (all local, deterministic, stateless, no AI)

1. **Samosa batch** (`text_tool` action `samosa_batch`,
   creative making): "samosa 10 kg dough, 50 g dough a samosa,
   sell ₹15 each, cost ₹1200" → 200 samosas, 0 g left, ₹3,000
   if all sell, ₹1,800 over the cost entered.
   Sell/cost optional in order; a missing one never fakes a
   margin, and a cost above the sale value is shown plainly
   as short. Note: filling, frying oil, fuel and unsold
   samosas are outside.
2. **Kite batch** (`kite_batch`, creative making): "kite 50
   sheets, 4 kites a sheet, sell ₹15 each, cost ₹400" → 200
   kites, ₹3,000 if all sell, ₹2,600 over the cost entered.
   Sell/cost optional in order. Note: sticks, string, glue,
   torn sheets and unsold kites are outside.
3. **Leaf plates** (`leaf_plates`, creative making):
   "leaf plates 1000 leaves, 5 leaves a plate, sell ₹3 a
   plate" → 200 plates, 0 leaves left, ₹600 if all sell.
   Sell price optional. Note: torn or dry leaves, stitching
   pins and unsold plates are outside.
4. **Broom batch** (`broom_batch`, creative making): "broom
   20 kg grass, 250 g a broom, sell ₹60 each, cost ₹700" →
   80 brooms, 0 g left, ₹4,800 if all sell, ₹4,100 over the
   cost entered. Sell/cost optional in order. Note: binding,
   handles, drying loss and unsold brooms are outside.
5. **Cotton wicks** (`cotton_wicks`, creative making):
   "wicks 500 g cotton, 2 g a wick, 100 wicks a pack, sell
   ₹20 a pack" → 250 wicks, 2 packs, 50 wicks and 0 g left,
   ₹40 if all sell. Sell price optional. Two stages, both
   leftovers shown. Note: rolling loss, packet material and
   unsold packs are outside.
6. **Jute bags** (`jute_bags`, creative making): "jute bags
   30 metres cloth, 0.5 metres a bag, sell ₹120 each, cost
   ₹1800" → 60 bags, 0 metres left, ₹7,200 if all sell,
   ₹5,400 over the cost entered. Sell/cost optional in
   order. Note: lining, handles, stitching, printing and
   unsold bags are outside.
7. **Metro card** (`metro_card`): "metro card ₹500, ₹30 a
   trip, 2 trips a day" → 16 trips, ₹20 left exactly, 8 full
   days. Trips a day optional. Note: card deposit, discounts,
   fare changes and expiry are outside — Sangam has no live
   fare and does not check one.
8. **Filter candle** (`filter_candle`): "filter candle
   ₹450, lasts 6 months, 3 years" → ₹75 a month, ₹900 a
   year, 6 candles cover 3 years, ₹2,700 in all. Years
   optional; without it no total is faked. Note: water
   quality, other filter parts and service visits are
   outside — Sangam does not say when a candle should be
   changed.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p43_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p43cre`): samosa dough/margin and
  leftover/no-price + refusals; kite sheets/margin and
  no-price + refusals; leaf plates/leftover and no-price +
  refusals; broom grass/margin and leftover/no-price +
  refusals; wicks two-stage packs/leftovers and no-price +
  refusals; jute cloth/margin and leftover/no-price +
  refusals; metro trips/exact leftover/full days and
  no-days + refusals; filter candle a-month/a-year/years
  total, no-years honesty, uneven months rounding up, and
  refusals; routes (all eight actions, unauth refused),
  agent enums/descriptions, password absent from the agent
  enum, UI labels.
- Neighbours: new + P42–P30 creative + P18/P19 everyday
  **140 passed** (isolated runner; P42's same set was 131,
  +9 new).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/p43cre-probe`, no provider): welcome → Begin →
  create account through the real UI, command palette
  (Ctrl+P) → Open Calendar → everyday form ran all eight new
  actions with correct results shown (samosa 200/₹1,800 over,
  kite 200, leaf plates 200, broom 80, wicks 250/2 packs,
  jute 60, metro 16 trips/₹20 left/8 days, filter candle
  ₹75 a month/6 candles/₹2,700), mobile 390px overflow 0
  and metro re-run, **13/13 checks, 0 page errors** desktop
  and mobile. life.js was not requested on first load.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0, ruff on
  touched backend + new test **188 = base 188** (new test
  file itself clean).
- Extra edge probes (manual, same venv): samosa 7.5 kg at
  45 g (166 samosas, 30 g left, cost above sale shown as
  ₹425 short); kite 33 sheets at 5 (165, ₹350 short); leaf
  plates 2,500 at 6 (416 plates, 4 leaves left); broom
  12.5 kg at 275 g (45 brooms, 125 g left); wicks 1,000 g at
  1.5 g into 50-packs (666 wicks, 13 packs, 16 + 1 g left);
  jute 47 m at 0.75 m (62 bags, 0.5 m left); metro ₹333 at
  ₹17 (19 trips, ₹10 left, 6 full days at 3 a day); filter
  candle ₹499 lasting 7 months (₹71.29 a month, 4 candles
  cover 2 years); zero dough, 0 kites a sheet, 99 leaves a
  plate, 99 trips a day and 99 years all refused plainly.

## Honest leftovers

- Samosa batch counts dough only; filling weight, rolling
  loss and frying are outside the entered cost, and no
  taste or size claim is made.
- Kite batch assumes every sheet cuts cleanly at the
  entered count; sticks, string and torn paper are extra.
- Leaf plates assumes one leaves-a-plate count; leaf size
  mix and drying shrinkage are not modelled.
- Broom batch assumes the entered grams a broom; grass
  moisture and binding material are outside.
- Cotton wicks assumes the entered grams a wick; rolling
  tightness and packet material are outside.
- Jute bags is cloth length only — cloth width, cutting
  layout, seams and handles are the maker's own entered
  metres-a-bag or outside; no layout is optimised.
- Metro card takes the entered fare as agreed; it does not
  know any city's fare, discount, deposit or expiry, and
  says so.
- Filter candle takes the entered months as given; it makes
  no water-safety claim and does not say when to change a
  candle.
- ARCHITECTURE.md test-file count not edited in this batch
  (631 by `count_docs_numbers.py` in this worktree); the
  coordinator reconciles the merged Phase 43 count across
  parallel batches.
