# P35-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p35-creative`, base `9b7756df` (Phase 34 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched; local only,
no push/packaging, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `everyday_tool` agent tool, lazy
frontend module), so route/tool/table shape is unchanged
(+1 test file, 573 test files / 567 top-level in this
worktree — coordinator reconciles the merged count).
DESIGN.md followed: plain labels first ("Auto fare",
"Parcel charge", "Frame moulding", "Voiceover time"), no new
visual language, no duplicate title bar, options added to the
existing everyday select in the lazy Calendar module so first
load does not grow. Approval rules preserved: `everyday_tool`
stays read-only pure compute. Password maker stays out of the
agent tool (pinned by test). All eight new tools are
agent-exposed: each is pure arithmetic/explanation on numbers
the user enters, with the fare/price/pace decision explicitly
never taken; chmod only explains, it changes no file.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P34 record and earlier (gold/wage/printing/milk/sheet-cut/
yarn/pump/bus-pass; slab bill/CGPA/steel/plaster/EV/
recharge/grain/dilution; rainwater/LPG/stairs/power bank/
video size/typing/rent rise; concrete/solar/appliance/
field/list total/numbers/music; unit price, shop margin,
cash, inverter, download, bricks, wallpaper; print size/
fabric/knitting/garden/tempo/tank; recipe, paint/tiles,
travel, pay, tip/split, SRT/VTT, exact-paise money, fuel/
electricity/marks+attendance, SIP/clock/fractions, units,
ratio/Roman, amount in words/percent, colour, QR, money/
date tools, photo ops, speakable/transcript/subtitle voice
prep, encode/hash/regex code text). Verified absent
(searched `everyday.py`, `life.js`, `feature_tools.py`, plus
the wider backend/frontend for auto fare, parcel/courier
slabs, catering plates, fees instalments, frame moulding,
timelapse, voiceover timing, chmod): all eight below. No
medical or financial advice: every fare, price and pace
below is the user's own entered number — Sangam does the
arithmetic and refuses plainly when the input needed for
honesty is missing (differing parcel slab sizes, advance
above the catering total, a photo gap longer than the
recording, a speaking pace outside 40–300 words a minute,
chmod digits outside 0–7).

## Landed (all local, deterministic, stateless, no AI)

1. **Auto fare** (`text_tool` action `auto_fare`): "auto
   ₹30 first 1.5 km, ₹15 per km, trip 7 km, waiting 10
   minutes at ₹2 a minute" → base ₹30 + 5.5 extra km
   ₹82.50 + waiting ₹20 = ₹132.50, parts paise-rounded.
   A trip inside the first distance is base fare only.
   Note: no live fare; night/luggage/toll/meter rounding
   excluded, match the meter or bill.
2. **Parcel charge** (`parcel_charge`): "parcel 2.5 kg,
   ₹80 first 500 g, ₹40 each extra 500 g" → 5 slabs, ₹240.
   Part slab counts whole; gram weight form accepted.
   Differing first/extra slab sizes refused plainly.
   Note: volumetric weight, fuel surcharge, insurance,
   remote-area and COD charges excluded unless entered.
3. **Catering plates** (`catering_plates`): "catering 200
   plates, ₹350 a plate, extra 10%, advance ₹20000" → 20
   extra whole plates, 220 in all, ₹77,000, balance
   ₹57,000. Extra plates round up (95 + 10% → 10 extra).
   Advance above the total refused with both figures.
   Note: menu/tax/service/transport/crockery/staff
   excluded unless in the entered plate price.
4. **Fees instalments** (`fees_instalments`): "fees
   ₹48000, 4 instalments, admission ₹5000" → 4 × ₹12,000,
   first payment ₹17,000, total ₹53,000. Paise remainder
   rides on the first instalments so they sum exactly
   (₹10,000 / 3 → 3,333.34 + 3,333.33 + 3,333.33);
   "installments" spelling accepted. Note: due dates,
   late fees, books, transport and discounts are the
   school's/institute's fee slip.
5. **Frame moulding** (`frame_moulding`, creative/design):
   "frame picture 12 inch x 18 inch, border 2 inch, ₹150
   per foot, waste 10%" → outer 16 × 22 inch, perimeter
   6.33 ft, 6.97 ft with waste, ₹1,045. Exact Fraction
   perimeter; inch/cm/ft/m mixed freely; border/waste
   optional in that order. Note: glass, backing, mount,
   fittings and labour excluded; measure before cutting.
6. **Timelapse** (`timelapse`, creative photo/video):
   "timelapse 2 hours, photo every 5 seconds, each photo
   8 MB, video 24 fps" → 1,441 photos (first frame at the
   start), 60.04 s clip, 11,528 MB (11.53 GB at 1,000 MB
   per GB, as card labels state). Photo size/fps optional
   in that order; a gap longer than the recording refused.
   Note: real photo sizes vary; keep spare card space.
7. **Voiceover time** (`voiceover_time`, voice): "voiceover
   900 words, 140 words a minute, 6 pauses of 2 seconds"
   → speaking 385.71 s + 12 s pauses = 6:38. Pace is the
   speaker's entered rehearsal pace; outside 40–300 words
   a minute refused as a probable typing slip. Note: real
   pace varies, names/numbers/retakes add time.
8. **Chmod permissions** (`chmod_calc`, code): "chmod 750"
   ↔ "chmod rwxr-x---", special bits both ways (4755 ↔
   rwsr-xr-x, 1777 ↔ rwxrwxrwt, 2755, combined 7755),
   owner/group/others in plain words. Digits outside 0–7
   and out-of-order letters refused with the example.
   Note: explanation only, does not change any file;
   ownership, ACLs and folder permissions also decide
   real access.

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) only.

## Evidence

- Failing-first: `tests/test_p35_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p35cre`): auto fare/waiting/short trip +
  refusals; parcel slabs/part slab + refusals; catering
  extra/advance + refusals; fees exact-paise remainder +
  refusals; frame perimeter/waste + refusals; timelapse
  frames/clip/storage + refusals; voiceover pace/pauses +
  refusals; chmod octal/symbolic/special bits + refusals;
  routes (all eight actions, unauth refused), agent
  enums/descriptions, password absent from the agent enum,
  UI labels.
- Neighbours: new + P34–P20 creative + P19/P18 everyday
  **127 passed** (isolated runner). Additions are in a lazy
  module (8 select options in life.js), so first-load does
  not grow.
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register through the real UI, command
  palette → Calendar everyday form ran all eight new
  actions with correct results shown (fare ₹132.5, parcel
  ₹240, catering balance ₹57,000, first fees payment
  ₹17,000, frame ₹1,045, 1,441 timelapse photos, voiceover
  6:38, chmod rwxr-x---), mobile 390px overflow 0,
  **11/11 checks, 0 page errors**.
- Gates: node --check clean on the touched JS module,
  frontend modules **155/155** parse+link
  (`--experimental-vm-modules`), design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (1,329 routes / 111 modules / 184 tables / 155 JS /
  573 test files in this worktree), ruff on touched backend
  + new test **188 = base 188** (three findings in added
  ranges fixed; new test file itself clean).
- Extra edge probes (manual, same venv): "rs" spelling auto
  fare inside first distance with waiting; 1 kg parcel
  slabs; paise plate price; "installments" spelling with
  ₹1 admission; cm frame with border/waste; timelapse fps
  without photo size; hour-long voiceover (1:02:30); chmod
  2755/1777/combined special bits. Out-of-order options
  (waiting/advance/waste/fps before their base clause),
  trailing junk, pace 400 and chmod 888 refused with the
  example; `rwxrwxrwx` correctly reads as 777.

## Honest leftovers

- Auto fare is entered-chart arithmetic; meter rounding,
  night and luggage rules are the city/operator's chart,
  not modelled beyond what is entered.
- Parcel charge is weight-slab arithmetic; volumetric
  weight and surcharges need the courier's own chart
  entered as slab prices, or a separate run.
- Catering extra plates are a whole-plate round-up of the
  entered percent; how many extra plates an event needs
  stays the caterer's/host's judgement.
- Fees instalments split the entered fees exactly; the
  school's due dates, late fees and discounts are not
  modelled.
- Frame moulding is outer-perimeter plus entered waste;
  rebate depth, moulding profile and true measured sizes
  govern the real cut (note says measure first).
- Timelapse counts the first frame at the start and uses
  the entered photo size; real file sizes vary by scene.
- Voiceover time is entered-pace arithmetic, not a
  recording; rehearsal timing governs.
- Chmod explains permission bits only; it never changes a
  file, and ACLs/ownership can override the plain reading.
- ARCHITECTURE.md test-file count updated in this worktree
  (572 → 573, 567 top-level); the coordinator reconciles
  the merged Phase 35 count across parallel batches.
