# P42-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-17)

Branch `p42-creative`, base `c7f72b8b` (Phase 41 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 625 test files / 619 top-level in this
worktree — coordinator reconciles the merged count; RESUME
head deliberately not edited in this batch). Plain labels
first ("Banana dozen", "Papad packs", "Idli plates",
"Rakhi batch"), no new visual language, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow (probe-verified: life.js not requested on
first load). Approval rules preserved: `everyday_tool` stays
read-only pure compute. Password maker stays out of the agent
tool (pinned by test). All eight new tools are agent-exposed:
each is pure arithmetic on numbers the user enters; every
price, pack size and grams/ml figure is the user's own
entered one, never a recommended one.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P41 record and earlier (egg tray/tuition/coconut/rangoli/
mehndi/agarbatti/diya/sugarcane; water can/meter/mandi/
garland/bead/banner/nursery/screen printing; laundry/
generator/tent/crochet/pickle/tractor/flour mill/borewell;
room rent/maid/tanker/spray/poultry/tailor/biogas/chit;
tiffin/coffee/resin/drip/library/baggage/barcode/cron;
newspaper/parking/cricket/SMS/candle/baker/slow-motion/
subnet; auto fare/parcel/catering/fees/frame/timelapse/
voiceover/chmod; gold/wage/printing/milk/sheet-cut/yarn/
pump/bus-pass; slab bill/CGPA/steel/plaster/EV/recharge/
grain/dilution; rainwater/LPG/stairs/power bank/video
size/typing/rent rise; concrete/solar/appliance/field/list
total/numbers/music; unit price, shop margin, cash,
inverter, download, bricks, wallpaper; print size/fabric/
knitting/garden/tempo/tank; recipe, paint/tiles, travel
incl. pace, pay, tip/split, SRT/VTT, exact-paise money,
fuel/electricity/marks+attendance, SIP/clock/fractions,
units, ratio/Roman, amount in words/percent, colour incl.
gradient steps, QR, money/date tools, photo ops,
speakable/transcript/subtitle voice prep, encode/hash/regex
code text). Verified absent (searched `everyday.py`,
`life.js`, `feature_tools.py` for banana, papad, idli,
panipuri, masala, rakhi, bangle, mango — all zero hits in
all three files). Nearest neighbours checked and kept
distinct: `egg_tray` is trays of eggs (not fruit by the
dozen), `coconut_sale` is nuts by count (not crates by
weight), `agarbatti_packs`/`pickle_jars` pack sticks/jars
(not papads/masala), `catering_plates` is plate counts
(not batter or puris into plates), `sugarcane_juice` is
glasses (not idli plates), `diya_batch` is clay (not rakhi
thread), `grain_sale`/`mandi_sale` are crop sale values
(not mango crates). No medical, financial or safety advice:
every price and rate is the user's own entered number —
Sangam does the arithmetic and refuses plainly when honesty
needs more (every banana spoilt, papads that fill no pack,
batter that fills no plate, a 5-litre idli, every puri
broken, masala that fills no packet, 9 m of thread in one
rakhi, every bangle broken, every kilo of mango spoilt, a
500 kg crate).

## Landed (all local, deterministic, stateless, no AI)

1. **Banana dozen** (`text_tool` action `banana_bunch`):
   "banana 20 dozen, ₹60 a dozen, spoilt 15 bananas" → 240
   bananas, 225 good, ₹1,200, ₹5.33 a good banana. Spoilt
   optional. Note: ripeness, size and delivery are the
   seller's side; the fruit itself is never judged.
2. **Papad packs** (`papad_packs`, creative making):
   "papad 500 papads, 10 papads a pack, sell ₹60 a pack,
   cost ₹1800" → 50 packs, 0 left, ₹3,000 if all sell,
   ₹1,200 over the cost entered. Sell/cost optional in
   order; a missing one never fakes a margin, and a cost
   above the sale value is shown plainly as short. Note:
   drying, breakage and packing material are outside.
3. **Idli plates** (`idli_plates`): "idli 5 litres batter,
   50 ml an idli, 4 idlis a plate, sell ₹40 a plate" → 100
   idlis, 25 plates, ₹1,000 if all sell, leftover idlis and
   batter ml shown. Sell price optional. Note: fermenting,
   steaming loss, chutney and sambar are outside.
4. **Panipuri plates** (`panipuri_plates`): "panipuri 600
   puris, broken 24 puris, 6 puris a plate, ₹30 a plate" →
   576 good puris, 96 plates, ₹2,880 if all sell. Broken
   optional. Note: filling, flavoured water and unsold
   puris are outside; taste is never judged.
5. **Masala packets** (`masala_packets`, creative making):
   "masala 5 kg, 100 g a packet, sell ₹45 a packet, cost
   ₹1200" → 50 packets, 0 g left, ₹2,250 if all sell,
   ₹1,050 over the cost entered. Sell/cost optional in
   order. Note: grinding loss, packet material and labels
   are outside; the blend is never judged.
6. **Rakhi batch** (`rakhi_batch`, creative making):
   "rakhi 200 rakhis, thread 30 cm each, thread ₹2 per
   metre, sell ₹20 each" → 60 metres of thread, ₹120,
   ₹4,000 if all sell, ₹3,880 over the thread cost. Thread
   price/sell price optional in order. Note: beads, motifs,
   packing and unsold rakhis are outside — margin is
   against thread only.
7. **Bangle sets** (`bangle_sets`): "bangles 576 bangles,
   broken 12 bangles, 12 bangles a set, sell ₹120 a set" →
   564 good, 47 sets, ₹5,640 if all sell. Broken/sell price
   optional in order. Note: size mix, colours and boxes are
   outside.
8. **Mango crate** (`mango_crate`): "mango 10 crates, 10 kg
   a crate, ₹80 per kg, spoilt 5 kg" → 100 kg, 95 kg
   sellable, ₹7,600. Spoilt optional. Note: variety,
   ripeness, crate weight and transport are buyer/seller
   terms; no mango rate is suggested.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p42_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/s42cre`): banana dozen/spoilt and plain
  + refusals; papad packs/margin and leftover/no-price +
  refusals; idli batter/plates/leftover-ml and no-price +
  refusals; panipuri broken/plates and leftover + refusals;
  masala packets/leftover and no-price + refusals; rakhi
  thread/margin and no-price + refusals; bangle sets/broken
  and leftover + refusals; mango crates/spoilt-kg and plain
  + refusals; routes (all eight actions, unauth refused),
  agent enums/descriptions, password absent from the agent
  enum, UI labels.
- Neighbours: new + P41–P30 creative + P18/P19 everyday
  **131 passed** (isolated runner; P41's same set was 122,
  +9 new).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/s42cre-probe`, no provider): register through
  the real UI (welcome → create account), command palette
  (Ctrl+P) → Calendar everyday form ran all eight new
  actions with correct results shown (banana ₹5.33 a good
  banana, papad 50 packs, idli 25 plates, panipuri 96
  plates, masala 50 packets, rakhi 60 metres, bangles 47
  sets, mango ₹7,600), mobile 390px overflow 0 and banana
  re-run, **13/13 checks, 0 page errors** desktop and
  mobile. life.js was not requested on first load.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0, ruff on
  touched backend + new test **188 = base 188** (new test
  file itself clean).
- Extra edge probes (manual, same venv): banana ₹55.50 × 7
  dozen less 3 spoilt (₹388.5, ₹4.8 a good banana); papad
  cost above sale value (₹610 short, shown plainly); idli
  2.5 litres at 45 ml (55 idlis, 18 plates, 1 idli + 25 ml
  left); panipuri 250 less 7 broken at 8 a plate (30
  plates, 3 left); masala cost above sale (₹420 short);
  rakhis 333 at 28 cm (93.24 m, ₹139.86 thread, ₹4,855.14
  over); bangles 1000 less 5 broken at 24 a set (41 sets,
  11 left); mango 7 crates at 9.5 kg, ₹85.50/kg less
  2.5 kg spoilt (64 kg sellable, ₹5,472); zero dozen, 200
  idlis a plate, 20 kg masala packet and zero crates all
  refused plainly.

## Honest leftovers

- Banana dozen is dozen arithmetic only; ripeness, size,
  delivery and bunch-vs-dozen counting stay outside.
- Papad packs assumes whole packs sell at the entered
  price; drying, breakage, packing and unsold packs are
  outside the entered cost.
- Idli plates assumes the entered ml an idli; batter
  density, fermenting rise and steaming loss are not
  modelled, and no softness claim is made.
- Panipuri plates assumes every plate sells at the entered
  count; filling, water, extra puris given and unsold
  stock are outside.
- Masala packets assumes the entered packet weight;
  grinding loss, moisture, packet/label cost and unsold
  packets are outside the entered cost.
- Rakhi batch margin is against thread cost only; beads,
  motifs, knots, packing and unsold rakhis are extra.
- Bangle sets assumes one set size; size/colour mix, boxes
  and unsold sets are outside.
- Mango crate takes the entered per-kg price as agreed;
  variety grading, crate tare weight and transport are not
  judged, and no mango price is suggested.
- ARCHITECTURE.md test-file count not edited in this batch
  (625 / 619 top-level in this worktree); the coordinator
  reconciles the merged Phase 42 count across parallel
  batches.
