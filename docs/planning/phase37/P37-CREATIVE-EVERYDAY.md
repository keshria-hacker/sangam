# P37-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p37-creative`, base `4ca884ad` (Phase 36 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 585 test files / 579 top-level in this
worktree — coordinator reconciles the merged count).
DESIGN.md followed: plain labels first ("Tiffin bill",
"Coffee brew", "Resin mix", "Cron explainer"), no new visual
language, no duplicate title bar, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow. Approval rules preserved: `everyday_tool`
stays read-only pure compute. Password maker stays out of the
agent tool (pinned by test). All eight new tools are
agent-exposed: each is pure arithmetic/explanation on numbers
or text the user enters; cron only explains, it schedules
nothing; a barcode number is a public identifier, checked
never stored.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P36 record and earlier (newspaper/parking/cricket/SMS/candle/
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
`life.js`, `feature_tools.py` for tiffin/mess, coffee, resin,
drip, library fine, baggage, barcode/ISBN, cron explainer):
all eight below. No medical, financial or safety advice:
every price, ratio and rate is the user's own entered
number — Sangam does the arithmetic and refuses plainly when
honesty needs more (skipped meals above the meals entered, a
resin price in the other basis than the mix, a cron field
outside its range, an `@daily` shortcut, a barcode shape it
does not know).

## Landed (all local, deterministic, stateless, no AI)

1. **Tiffin bill** (`text_tool` action `tiffin_bill`):
   "tiffin 26 days, 2 meals a day at ₹70, skipped 3 meals,
   delivery ₹300" → 49 of 52 meals billed, ₹3,430 + ₹300 =
   ₹3,730. Skipped/delivery optional in that order; skipped
   counted in meals, so which days were skipped is never
   guessed. Note: whether skipped meals are charged,
   holidays, extras and old balance are the service's rules.
2. **Coffee brew** (`coffee_brew`, creative kitchen):
   "coffee 500 ml water, ratio 1:15" → 33.33 g coffee;
   reverse "coffee 30 g, ratio 1:15" → 450 ml water. Ratio
   is coffee : water as entered; a ratio outside sane bounds
   refused as a typing slip. Note: grind, temperature and
   taste govern the cup; arithmetic, not a recipe.
3. **Resin mix** (`resin_mix`, creative making): "resin
   600 ml total, ratio 2:1, resin ₹900 per litre, hardener
   ₹1100 per litre" → 400 ml + 200 ml, ₹580 in all; grams
   with per-kg prices also accepted. A price in the other
   basis (per kg on a volume mix) is refused plainly —
   converting needs a density Sangam does not know; a
   missing price never fakes a total. Note: the label's
   stated basis (weight vs volume), cure and safety steps
   govern; none of that is approved here.
4. **Drip irrigation** (`drip_irrigation`): "drip 200
   plants, 2 emitters each, 4 litres an hour each, run 45
   minutes, tank 1000 litres" → 6 litres a plant, 1,200
   litres in all, 2 tank fills. Tank optional. Note: real
   flow shifts with pressure/height/clogs and crop need is
   the farmer's call — arithmetic, not watering advice.
5. **Library fine** (`library_fine`): "library book 12
   days late, ₹5 a day, grace 3 days, cap ₹200" → 9
   billable days, fine ₹45; cap bites, inside grace is ₹0.
   Grace/cap optional in that order. Note: holidays,
   renewals and lost-book charges are the library's.
6. **Excess baggage** (`excess_baggage`): "baggage 23 kg
   allowed, bag 27.5 kg, ₹400 per extra kg" → 4.5 kg over,
   ₹1,800 exact and ₹2,000 if a part kg counts whole —
   both shown because airlines differ and Sangam does not
   pick one. Within allowance states plainly, charge ₹0.
7. **Barcode check** (`barcode_check`, code/everyday):
   "barcode 9780306406157" → check digit 7 is right;
   12 digits works the check digit out and shows the
   complete number; a wrong digit is reported with the
   right one. ISBN-10 accepted incl. the letter X check
   ("barcode 097522980" → X). Note: a right check digit
   proves consistent typing only, not a genuine product.
8. **Cron explainer** (`cron_explain`, code): "cron 30 9
   * * 1-5" → runs at minute 30, at hour 9 (9 AM), every
   day of month, every month, Monday to Friday. Steps,
   ranges, lists and JAN/MON names explained; Sunday as 7
   folded to 0; out-of-range, backwards ranges, step 0
   and `@daily` refused with the five-field example. When
   both day fields are set, the standard cron either-match
   rule is stated. Note: explanation only, nothing is
   scheduled; no next run promised — the running machine's
   clock/timezone are not known here.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) only. EAN-13/ISBN check-digit rules and cron field
ranges are the public standards, written out as arithmetic.

## Evidence

- Failing-first: `tests/test_p37_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p37cre`): tiffin skipped/delivery +
  refusals; coffee ratio both ways + refusals; resin split/
  prices/basis refusal; drip per-plant/total/tank +
  refusals; library grace/cap + refusals; baggage exact/
  whole-kg/under-allowance + refusals; barcode EAN-13,
  partial, wrong digit, ISBN-10 and X check + refusals;
  cron fields/steps/names + refusals; routes (all eight
  actions, unauth refused), agent enums/descriptions,
  password absent from the agent enum, UI labels.
- Neighbours: new + P36–P20 creative + P19/P18 everyday
  **145 passed** (isolated runner).
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register through the real UI, command
  palette (Ctrl+P) → Calendar everyday form ran all eight
  new actions with correct results shown (tiffin ₹3,730,
  coffee 33.33 g, resin ₹580, drip 1,200 litres, fine ₹45,
  baggage ₹1,800/₹2,000, barcode check right, cron Monday
  to Friday), mobile 390px overflow 0, **10/10 checks, 0
  page errors**. First load: life.js is not in the static
  first-load graph (checked) and was not requested on first
  load in the probe; static-graph gzip-9 walk measured
  **448,751 B gz** (unchanged, budget <455,000, headroom
  6,249).
- Gates: node --check clean on the touched JS module,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (1,329
  routes / 111 modules / 184 tables / 155 JS / 585 test
  files in this worktree), ruff on touched backend + new
  test **188 = base 188** (new test file itself clean).
- Seam fix: `test_docs_routes_drift.py` still pinned the
  RESUME pointer to "Phase 35 COMPLETE section at the end"
  after Phase 36 close moved it (pre-existing on base
  `4ca884ad`, verified against HEAD); pin updated to Phase
  36, drift + perf + new tests **17 passed**.
- Extra edge probes (manual, same venv): "rs" tiffin with
  every meal skipped (₹0); decimal coffee ratio 1:16.7;
  resin by weight with per-kg prices and amounts-only with
  one price missing (no total faked); drip tank exactly
  covering a run; library 0 days late; baggage exactly at
  allowance; a second valid EAN-13 and an ISBN-10 with a
  wrong X; cron midnight/monthly, day-of-month + weekday
  either-match note, Sunday as 7, step-0 and backwards-
  range refusals. One real bug caught by the new tests and
  fixed: Decimal `//` truncates toward zero, so tank fills
  and whole-kg baggage used `math.ceil` instead.

## Honest leftovers

- Tiffin bill bills the entered days/meals minus entered
  skipped meals; the service's own skipped-meal, holiday
  and extras rules stay theirs, not modelled.
- Coffee brew is ratio arithmetic; it does not judge
  strength, grind or extraction.
- Resin mix splits by the entered ratio in the entered
  basis only; label basis, temperature, cure and safety
  govern the real pour.
- Drip irrigation assumes entered emitter flow is exact;
  pressure, height and clogging change real delivery.
- Library fine is one book at the entered rate/grace/cap;
  multi-book and lost-book rules are the library's.
- Excess baggage shows exact and whole-kg figures; which
  one the airline charges is not decided here.
- Barcode check covers EAN-13/ISBN-13 and ISBN-10 only;
  other symbologies (UPC-E, Code 128, QR payloads) are
  refused plainly, and genuineness is never claimed.
- Cron explainer covers the five standard fields; seconds
  fields, `?`/`L`/`#` extensions and `@` shortcuts are
  refused plainly, and no next run is computed.
- ARCHITECTURE.md test-file count updated in this worktree
  (584 → 585, 579 top-level); the coordinator reconciles
  the merged Phase 37 count across parallel batches.
