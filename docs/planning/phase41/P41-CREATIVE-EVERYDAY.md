# P41-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-17)

Branch `p41-creative`, base `7c43bccf` (Phase 40 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 619 test files / 613 top-level in this
worktree — coordinator reconciles the merged count; RESUME/
CODEX/CHANGELOG/ARCHITECTURE deliberately not edited in this
batch). DESIGN.md followed: plain labels first ("Egg tray",
"Tuition classes", "Rangoli powder", "Diya batch"), no new
visual language, no duplicate title bar, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow (probe-verified: life.js not requested on
first load). Approval rules preserved: `everyday_tool` stays
read-only pure compute. Password maker stays out of the agent
tool (pinned by test). All eight new tools are agent-exposed:
each is pure arithmetic on numbers the user enters; every
price, fee, spread rate and grams-a-cone figure is the user's
own entered one, never a recommended one.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the P40
record and earlier (water can/meter/mandi/garland/bead/banner/
nursery/screen printing; laundry/generator/tent/crochet/
pickle/tractor/flour mill/borewell; room rent/maid/tanker/
spray/poultry/tailor/biogas/chit; tiffin/coffee/resin/drip/
library/baggage/barcode/cron; newspaper/parking/cricket/SMS/
candle/baker/slow-motion/subnet; auto fare/parcel/catering/
fees/frame/timelapse/voiceover/chmod; gold/wage/printing/
milk/sheet-cut/yarn/pump/bus-pass; slab bill/CGPA/steel/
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
regex code text). Verified absent (searched `everyday.py`,
`life.js`, `feature_tools.py` for egg tray, tuition, coconut,
rangoli, mehndi, agarbatti, diya, sugarcane — all zero hits
in all three files). Nearest neighbours checked and kept
distinct: `poultry_feed` is bird feed bags (not egg trays),
`fees_instalments` splits a total fee (not per-class tuition
less missed classes), `grain_sale`/`mandi_sale` are crop sale
values (not nuts less spoilt ones), `candle_batch` is wax
jars with fragrance (not clay diyas), `pickle_jars` packs by
jar weight (not sticks into packs), `tailor_cloth` is
stitching (not mehndi cones), `catering_plates` is plate
counts (not juice glasses and litres). No medical, financial
or safety advice: every price, fee and rate is the user's own
entered number — Sangam does the arithmetic and refuses
plainly when honesty needs more (300 eggs in one tray, every
egg broken, more tuition classes missed than held, every
coconut spoilt, transport eating the whole coconut sale, a
300 ft rangoli, powder that fills no mehndi cone, sticks
that fill no agarbatti pack, 9 kg of clay in one diya, a
5-litre juice glass).

## Landed (all local, deterministic, stateless, no AI)

1. **Egg tray** (`text_tool` action `egg_tray`): "eggs 10
   trays, 30 eggs a tray, ₹180 a tray, broken 12 eggs" → 300
   eggs, 288 good, ₹1,800, ₹6.25 a good egg. Broken
   optional. Note: egg size, freshness and delivery are the
   seller's side; the eggs themselves are never judged.
2. **Tuition classes** (`tuition_classes`): "tuition 16
   classes a month at ₹500 a class, missed 2 classes" → 14
   attended, ₹7,000 for those, ₹1,000 for the missed;
   payable + missed = full amount to the paisa. Missed
   optional. Note: whether a missed class is charged, made
   up or refunded is the teacher's own rule — the missed
   amount is shown apart, never assumed away.
3. **Coconut sale** (`coconut_sale`): "coconut 500 nuts at
   ₹18 each, spoilt 20 nuts, transport ₹1000" → 480
   sellable, ₹8,640 sale, ₹7,640 in hand. Spoilt/transport
   optional in order. Note: nut size, water, husk or copra
   value and weighing are the buyer/seller terms.
4. **Rangoli powder** (`rangoli_powder`, creative making):
   "rangoli 3 ft x 3 ft, powder 50 g per sq ft, colours 5,
   powder ₹80 per kg" → 9 sq ft, 450 g, about 90 g a colour
   if split evenly, ₹36. Colours/price optional in order; a
   missing price never fakes a total. Note: the spread rate
   is the maker's entered one and a real design uses colours
   unevenly — the even split is labelled a guide.
5. **Mehndi cones** (`mehndi_cones`, creative making):
   "mehndi 1000 g powder, 30 g a cone, sell ₹25 a cone" →
   33 cones, 10 g left, ₹825 if all sell. Sell price
   optional. Note: liquid, oils, cone plastic, mixing loss
   and paste keeping are outside; the paste and its stain
   are never judged.
6. **Agarbatti packs** (`agarbatti_packs`, creative making):
   "agarbatti 1000 sticks, 20 sticks a pack, sell ₹40 a
   pack, cost ₹1200" → 50 packs, 0 sticks left, ₹2,000 if
   all sell, ₹800 over the cost entered. Sell/cost optional
   in order; a missing one never fakes a margin, and a cost
   above the sale value is shown plainly as short. Note:
   packaging, fragrance, breakage and unsold packs are
   outside.
7. **Diya batch** (`diya_batch`, creative making): "diyas
   200 diyas, clay 100 g each, clay ₹20 per kg, sell ₹15
   each" → 20 kg of clay, ₹400, ₹3,000 if all sell, ₹2,600
   over the clay cost. Clay price/sell price optional in
   order. Note: drying, firing fuel, breakage, paint and
   unsold diyas are outside — margin is against clay only.
8. **Sugarcane juice** (`sugarcane_juice`): "sugarcane
   juice 100 glasses, 250 ml a glass, ₹30 a glass, cane
   ₹2000" → 25 litres, ₹3,000 sale, ₹1,000 left after the
   cane cost entered. Cane optional; a cane cost above the
   sale is shown plainly as short. Note: ice, lemon, ginger,
   cups, machine power and unsold juice are outside; the
   juice itself is never judged.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p41_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p41cre`): egg trays/broken and no-broken
  + refusals; tuition missed/parts-sum and no-missed +
  refusals; coconut spoilt/transport and plain + refusals;
  rangoli colours/price and no-price + refusals; mehndi
  cones/leftover and no-price + refusals; agarbatti
  packs/margin and leftover/no-price + refusals; diya
  clay/margin and no-price + refusals; sugarcane
  litres/left-after-cane and no-cane + refusals; routes
  (all eight actions, unauth refused), agent enums/
  descriptions, password absent from the agent enum, UI
  labels.
- Neighbours: new + P40–P30 creative + P18/P19 everyday
  **122 passed** (isolated runner).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/p41cre-probe`, no provider): register/login
  through the real UI, command palette (Ctrl+P) → Calendar
  everyday form ran all eight new actions with correct
  results shown (egg ₹6.25 a good egg, tuition ₹7,000,
  coconut ₹7,640 in hand, rangoli 450 g, mehndi 33 cones,
  agarbatti 50 packs, diya 20 kg of clay, sugarcane 25
  litres), mobile 390px overflow 0 and egg tray re-run,
  **14/14 checks, 0 page errors** desktop and mobile.
  life.js was not requested on first load in the probe.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (111 route
  modules; 619 test files / 613 top-level in this worktree),
  ruff on touched backend + new test **188 = base 188**
  (new test file itself clean).
- Extra edge probes (manual, same venv): eggs ₹175.50 × 3
  trays less 7 broken (₹526.5, ₹6.34 a good egg); tuition
  all 8 classes missed (₹0 payable, ₹2,666.64 missed —
  shown, not refused, since the teacher's rule decides);
  coconut 333 nuts at ₹17.50 less 3 spoilt (₹5,775);
  rangoli 2.5×4 ft priced without colours (450 g, ₹40.5);
  mehndi 750 g at 28 g a cone (26 cones, 22 g left, ₹780);
  agarbatti cost above sale value (₹75 short, shown
  plainly); diyas 333 at 90 g (29.97 kg, ₹674.33 clay,
  ₹3,321.67 over); sugarcane cane above sale (₹200 short,
  shown plainly); zero trays, 200 tuition classes, 99
  rangoli colours and zero glasses all refused plainly.

## Honest leftovers

- Egg tray is tray arithmetic only; egg size, freshness,
  delivery and tray return/deposit rules stay outside.
- Tuition classes assumes one entered fee a class; subject
  mixes, monthly caps, make-up classes and refund rules are
  the teacher's own and are not modelled.
- Coconut sale takes the entered nut price as agreed; size
  grading, water/husk/copra value and weighing cuts are not
  judged, and no nut price is suggested.
- Rangoli powder assumes the entered spread over the whole
  rectangle; outlines vs filled parts, floor texture and
  uneven colour use mean the even split is only a guide.
- Mehndi cones assumes the entered powder a cone; liquid
  and oil weight, mixing loss, cone size and paste keeping
  time are not added, and no stain claim is made.
- Agarbatti packs assumes whole packs sell at the entered
  price; packaging, fragrance cost, breakage, credit sales
  and unsold stock are outside the entered cost.
- Diya batch margin is against clay cost only; firing fuel,
  breakage, paint, wicks/oil and unsold diyas are extra.
- Sugarcane juice assumes every glass sells at the entered
  size; ice and flavourings displacing juice, cups, machine
  power and unsold juice are outside.
- ARCHITECTURE.md test-file count not edited in this batch
  (619 / 613 top-level in this worktree); the coordinator
  reconciles the merged Phase 41 count across parallel
  batches.
