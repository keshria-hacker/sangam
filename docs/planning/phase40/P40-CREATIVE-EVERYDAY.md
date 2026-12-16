# P40-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p40-creative`, base `a3f86896` (Phase 39 COMPLETE + late
defect fixes). Counts 729/4/0 unchanged; language held; flagged
(voice cloning/FaceSwap/analytics/OS tweaking) untouched; local
only, no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 611 test files in this worktree — coordinator
reconciles the merged count; RESUME/CODEX/CHANGELOG/
ARCHITECTURE deliberately not edited in this batch).
DESIGN.md followed: plain labels first ("Water can", "Meter
units", "Mandi sale", "Flex banner"), no new visual language,
no duplicate title bar, options added to the existing everyday
select in the lazy Calendar module so first load does not grow
(probe-verified: life.js not requested on first load). Approval
rules preserved: `everyday_tool` stays read-only pure compute.
Password maker stays out of the agent tool (pinned by test).
All eight new tools are agent-exposed: each is pure arithmetic
on numbers the user enters; commission, waste and sowing-extra
are the user's own entered figures, never recommended ones.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P39 record and earlier (laundry/generator/tent/crochet/pickle/
tractor/flour mill/borewell; room rent/maid/tanker/spray/
poultry/tailor/biogas/chit; tiffin/coffee/resin/drip/library/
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
regex code text). Verified absent (searched `everyday.py`,
`life.js`, `feature_tools.py` for water can, meter reading,
garland, bead necklace, flex banner/banner, nursery/seedling,
screen print — all zero hits; "mandi" appeared once, in
grain_sale's note saying mandi fees are excluded, which
mandi_sale now fills). Nearest neighbours checked and kept
distinct: `water_tanker` is tanker loads (not 20-litre can
refills), `slab_bill` starts from units already counted (not
two meter readings), `grain_sale` is the gross sale value
(not net after commission), `frame_moulding` is picture
framing (not banner area), `printing_cost` is pages (not
shirts plus a screen), `field` is seed/fertiliser per acre
(not tray cells), `tailor_cloth` is stitching (not printing).
No medical, financial or safety advice: every price, rate,
commission, waste and extra is the user's own entered number
— Sangam does the arithmetic and refuses plainly when honesty
needs more (a 200-litre "can", a backwards meter reading
never guessed into a rollover, deductions eating the whole
mandi sale, 9,000 flowers in one garland, an 80 mm bead, a
600 ft banner, 5,000 cells in one tray).

## Landed (all local, deterministic, stateless, no AI)

1. **Water can** (`text_tool` action `water_can`): "water can
   20 litres at ₹40, 15 cans a month, deposit ₹150" → 300
   litres a month, ₹600 (₹2 a litre); deposit kept apart,
   first payment ₹750. Deposit optional. Note: delivery,
   empty-can return and deposit refund are the supplier's
   rules; the water itself is never judged.
2. **Meter units** (`meter_units`): "meter reading 12345 to
   12595, ₹7 per unit" → 250 units, ₹1,750 at the entered
   rate; equal readings honestly give 0 units / ₹0. A
   backwards reading is refused plainly — rollover, replaced
   meter and typing slip look the same, so none is guessed.
   Note: slabs, fixed charges, taxes and arrears are the
   printed bill's own.
3. **Mandi sale** (`mandi_sale`): "mandi sale ₹50000,
   commission 2%, transport ₹1500, labour ₹500" → commission
   ₹1,000, deductions ₹3,000, ₹47,000 in hand; net +
   deductions = sale to the paisa. Transport/labour optional
   in order. Note: weighing, moisture/quality cuts, market
   fees and payment timing match the slip.
4. **Flower garland** (`flower_garland`, creative making):
   "garland 12 garlands, 80 flowers each, waste 10%, flowers
   ₹300 per 100" → 960 flowers, 1,056 with waste, buy 11
   hundreds, ₹3,300. Waste/price optional in order; a missing
   price never fakes a total. Note: string, leaves, tying
   time and freshness are outside.
5. **Bead necklace** (`bead_necklace`, creative making):
   "bead necklace 45 cm long, bead 8 mm, strand 40 cm at
   ₹120" → 57 beads, 2 strands, 43 beads spare, ₹240.
   Strand/price optional in order. Note: clasp, knots,
   spacers and thread take extra length; spare is a floor.
6. **Flex banner** (`flex_banner`, creative printing): "flex
   banner 6 ft x 3 ft, ₹25 per sq ft, 4 banners" → 18 sq ft,
   ₹450 a banner, ₹1,800 in all. Banners optional. Note:
   design, frame, eyelets, fitting and minimum-size charges
   are the print shop's rules.
7. **Nursery trays** (`nursery_trays`): "nursery 1000
   seedlings, 98 cells a tray, extra 10%, tray ₹60" → sow
   1,100, 12 trays, 1,176 cells, 76 spare, ₹720. Extra/price
   optional in order; the extra is the grower's own allowance,
   no germination figure is recommended. Note: seed, medium,
   watering and actual emergence are the nursery's side.
8. **Screen printing** (`screen_printing`, creative making):
   "screen printing 100 shirts, ₹80 a shirt, screen ₹500" →
   printing ₹8,000 + screen ₹500 = ₹8,500, ₹85 a shirt.
   Screen optional. Note: shirts themselves, extra colours
   or screens, ink and delivery are the printer's rules.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p40_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/s40cre`): water can monthly/deposit and
  no-deposit + refusals; meter units, zero-use and backwards
  refusal; mandi net/parts-sum and commission-only +
  refusals; garland waste/hundreds and no-price + refusals;
  bead strands/spare and beads-only + refusals; banner
  per/total and one banner + refusals; nursery trays/spare
  and no-price + refusals; screen printing per-shirt and
  no-screen + refusals; routes (all eight actions, unauth
  refused), agent enums/descriptions, password absent from
  the agent enum, UI labels. (First post-fix run still failed
  9: `text_tool` has its own action allowlist tuple besides
  the dispatch table — both now carry the eight actions.)
- Neighbours: new + P39–P30 creative + P18/P19 everyday
  **113 passed** (isolated runner).
- Chromium probe (Playwright, real browser, fresh scratch DB
  at `/dev/shm/s40cre-probe`, no provider): login through the
  real UI, command palette (Ctrl+P) → Calendar everyday form
  ran all eight new actions with correct results shown
  (water can ₹750 first payment, meter 250 units, mandi
  ₹47,000, garland ₹3,300, bead 57 beads, banner ₹1,800,
  nursery 12 trays, screen printing ₹8,500), mobile 390px
  overflow 0 and water can re-run, **13/13 checks, 0 page
  errors** desktop and mobile. life.js was not requested on
  first load in the probe.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (1,329
  endpoint rows / 111 modules / 184 tables / 156 JS / 611
  test files in this worktree), ruff on touched backend +
  new test **188 = base 188** (new test file itself clean).
- Extra edge probes (manual, same venv): water can ₹33.33 × 7
  (₹233.31, ₹1.67/litre); meter 9990→10010 at ₹6.25 (20
  units, ₹125); mandi ₹1,25,000 at 2.5% + labour (₹119,875);
  garland 153 flowers bought as 2 hundreds (₹500); bead 38 cm
  / 6 mm with a 38 cm strand (64 beads, 2 strands, 62 spare);
  banner 5.5×2.5 ft at ₹22.50 × 3 (₹309.38 a banner,
  ₹928.14 — parts sum to total); nursery extra 0% (250 sown,
  3 trays); screen printing 33 shirts (₹87.12 a shirt);
  backwards meter, deductions ≥ sale and a strand shorter
  than one bead all refused plainly.

## Honest leftovers

- Water can is refill arithmetic only; can quality, delivery
  charges per trip and deposit refund timing stay outside.
- Meter units is a reading difference at one entered rate;
  slab tariffs (slab_bill), fixed charges, taxes, arrears
  and estimated/average bills are not modelled, and a
  backwards reading needs the user's own check.
- Mandi sale takes the entered commission/charges as agreed;
  weighing, moisture and quality cuts and market-fee rules
  are not judged, and no commission rate is suggested.
- Flower garland assumes every garland takes the entered
  flower count and flowers sell by the hundred; mixed
  flowers, leaves and tying labour are extra.
- Bead necklace lays beads edge to edge; clasp, knots,
  spacers, bead-hole size and thread stretch are not added.
- Flex banner is flat area at the entered rate; design,
  frame, eyelets, fitting, material grade and minimum-size
  charges are extra.
- Nursery trays assumes one seed a cell and the entered
  extra; germination, medium, watering and hardening are
  not judged or recommended.
- Screen printing covers one entered screen; extra colours,
  garment cost, ink, misprints and delivery are outside.
- ARCHITECTURE.md test-file count not edited in this batch
  (611 in this worktree); the coordinator reconciles the
  merged Phase 40 count across parallel batches.
