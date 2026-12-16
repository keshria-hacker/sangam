# P39-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p39-creative`, base `19decf52` (Phase 38 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 603 test files in this worktree — coordinator
reconciles the merged count; RESUME/CODEX/CHANGELOG/
ARCHITECTURE deliberately not edited in this batch).
DESIGN.md followed: plain labels first ("Laundry bill",
"Generator fuel", "Tent hire", "Borewell cost"), no new
visual language, no duplicate title bar, options added to
the existing everyday select in the lazy Calendar module so
first load does not grow (probe-verified: life.js not
requested on first load). Approval rules preserved:
`everyday_tool` stays read-only pure compute. Password maker
stays out of the agent tool (pinned by test). All eight new
tools are agent-exposed: each is pure arithmetic on numbers
the user enters; diesel use, yarn a square and milling loss
are the user's own entered figures, never recommended ones.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P38 record and earlier (room rent/maid/tanker/spray/poultry/
tailor/biogas/chit; tiffin/coffee/resin/drip/library/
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
`life.js`, `feature_tools.py` for laundry/dhobi, generator,
chairs, crochet blanket, pickle, tractor, flour mill/chakki,
borewell — all zero hits). Nearest neighbours checked and
kept distinct: `fuel` is vehicle mileage (not generator
run-hours), `knitting` is gauge stitches/rows and
`yarn_balls` is pattern length (not blanket squares by
weight), `catering_plates` is food plates (not furniture
hire), `field` is seed/fertiliser per acre (not tractor
hire), `grain_sale` is selling grain (not milling it),
recipe scaling is ingredients (not jar packing). No medical,
financial or safety advice: every price, rate and loss is
the user's own entered number — Sangam does the arithmetic
and refuses plainly when honesty needs more (a generator
drinking 50 litres an hour, 900 g yarn in one square, a jar
bigger than the pickle ready, casing deeper than the hole,
an 80% milling loss).

## Landed (all local, deterministic, stateless, no AI)

1. **Laundry bill** (`text_tool` action `laundry_bill`):
   "laundry 5 kg at ₹60 per kg, iron 20 clothes at ₹10
   each" → washing ₹300 + ironing ₹200 = ₹500; parts sum
   to the total to the paisa. Ironing optional. Note:
   minimum charge, dry cleaning, delivery and the
   laundry's slip govern.
2. **Generator fuel** (`generator_fuel`): "generator 2
   litres an hour, run 6 hours, diesel ₹95 per litre, tank
   15 litres" → 12 litres, ₹1,140, 1 tankful, a full tank
   lasts about 7.5 hours. Tank optional. Note: real use
   shifts with load; fuel storage and exhaust safety follow
   the maker's instructions, none approved here.
3. **Tent hire** (`tent_hire`): "tent hire 200 chairs at
   ₹15 each, 20 tables at ₹100 each, 2 days" → ₹5,000 a
   day, ₹10,000 in all. Tables/days optional in order.
   Note: transport, setting up and damage deposit are the
   tent house's rules.
4. **Crochet blanket** (`crochet_blanket`, creative
   making): "crochet blanket 10 squares wide, 12 squares
   long, 15 g yarn a square, ball 100 g at ₹120" → 120
   squares, 1,800 g yarn, 18 balls, ₹2,160. Ball/price
   optional in order; a missing price never fakes a total.
   Note: joining, border and tension use extra yarn; same
   dye lot.
5. **Pickle jars** (`pickle_jars`, creative kitchen):
   "pickle 5 kg ready, 250 g a jar, sell ₹150 a jar" → 20
   jars, last jar 250 g, ₹3,000 if every jar sells; a part
   last jar is stated exactly (5.2 kg → 21 jars, last
   200 g). Price optional. Note: jar/oil/label costs not
   included; cleanliness, sealing and shelf life are the
   recipe's side, never judged here.
6. **Tractor hire** (`tractor_hire`): "tractor 5 acres,
   1.5 hours an acre, ₹900 an hour" → 7.5 hours, ₹6,750;
   or "tractor 5 acres at ₹2500 an acre" → ₹12,500. Note:
   diesel, driver, travel and minimum-charge rules are the
   owner's.
7. **Flour mill** (`flour_mill`): "flour mill 50 kg wheat,
   grinding ₹4 per kg, loss 2%" → ₹200, about 49 kg back,
   ₹4.08 a kg of flour; "chakki …" spelling accepted.
   Loss optional and entered; without it the same weight
   is shown back, never a guessed loss. Note: cleaning,
   moisture and the mill's weighing govern.
8. **Borewell cost** (`borewell_cost`): "borewell 300 feet
   at ₹90 per foot, casing 100 feet at ₹250 per foot" →
   drilling ₹27,000 + casing ₹25,000 = ₹52,000. Casing
   optional, refused deeper than the hole. Note: pump,
   pipes, dry-hole rules and drilling permission are
   outside; Sangam judges none of them.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only.

## Evidence

- Failing-first: `tests/test_p39_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/s39cre`): laundry wash+iron and
  wash-only + refusals; generator litres/cost/tankfuls and
  no-tank + refusals; tent per-day/total and chairs-only +
  refusals; crochet squares/yarn/balls/cost and yarn-only
  + refusals; pickle jars/part last jar/sale value and
  no-price + refusals; tractor by hour and by acre +
  refusals; flour mill loss/chakki spelling/no-loss +
  refusals; borewell drilling+casing and drilling-only +
  refusals; routes (all eight actions, unauth refused),
  agent enums/descriptions, password absent from the agent
  enum, UI labels.
- Neighbours: new + P38–P30 creative **90 passed**;
  P18+P19 everyday **14 passed** (isolated runner).
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register through the real UI, skip
  onboarding, command palette (Ctrl+P) → Calendar everyday
  form ran all eight new actions with correct results
  shown (laundry ₹500, generator ₹1,140, tent ₹10,000,
  crochet ₹2,160, pickle ₹3,000, tractor ₹6,750, flour
  mill 49 kg back, borewell ₹52,000), mobile 390px
  overflow 0, **13/13 checks, 0 page errors**. life.js was
  not requested on first load in the probe.
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (1,329
  endpoint rows / 111 modules / 184 tables / 156 JS / 603
  test files in this worktree), ruff on touched backend +
  new test **188 = base 188** (new test file itself clean).
- Extra edge probes (manual, same venv): laundry 2.5 kg +
  7 ironed (₹246.50); generator 0.8 l/h with a 2-litre
  tank (2 tankfuls); tent chairs-only over 3 days
  (₹3,750); crochet ball without price (20 balls, 40 g
  spare, no total faked); pickle 1 kg into 333 g jars
  (4 jars, last jar 1 g, stated honestly); tractor
  ₹2,800 an acre with comma amount; chakki jowar loss 0%;
  casing exactly the full depth; jar bigger than the
  pickle, casing deeper than the hole and 51% milling
  loss all refused plainly.

## Honest leftovers

- Laundry bill is weight-plus-ironing only; per-piece wash
  pricing, dry cleaning and minimum charges stay outside.
- Generator fuel assumes the entered litres-an-hour holds
  at the entered load; part-load curves are not modelled.
- Tent hire covers chairs/tables by the day; shamiana/
  stage/lighting items, transport and deposit are extra.
- Crochet blanket assumes every square weighs the entered
  grams; joining and border yarn are not added.
- Pickle jars is packing arithmetic; recipe, hygiene,
  sealing, shelf life and selling costs are not judged or
  included, and a 1 g last jar is shown as-is rather than
  rounded away.
- Tractor hire takes the entered rate as agreed; which
  implement, soil condition and repeat passes are outside.
- Flour mill loss is the entered percent only; bran/flour
  split and moisture are not modelled.
- Borewell cost excludes pump, pipes, cable, transport
  and dry-hole terms, and says nothing about permission
  or whether water will be found.
- ARCHITECTURE.md test-file count not edited in this batch
  (603 in this worktree); the coordinator reconciles the
  merged Phase 39 count across parallel batches.
