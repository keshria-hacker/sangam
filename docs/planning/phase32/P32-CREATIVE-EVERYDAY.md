# P32-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p32-creative`, base `d7a7f4d4` (Phase 31 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice
cloning/FaceSwap/analytics/OS tweaking) untouched — voice
cloning and FaceSwap explicitly not built; local only, no
push/packaging, coordinator merges. No new route, tool, table
or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend
modules), so route/tool/table shape and ARCHITECTURE.md are
unchanged (+1 test file, 555 test files). DESIGN.md followed:
plain labels first ("Rainwater from roof", "LPG cylinder
days", "Contact sheet copies"), no new visual language.
Approval rules preserved: `everyday_tool` stays read-only
pure compute; `edit_photo` still requires approval and saves
a copy, original unchanged. Password maker stays out of the
agent tool (pinned by test).

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P31 record and earlier (concrete/solar/appliance/field/list
total/numbers/music, drawing grid; unit price, shop margin,
cash, inverter, download, bricks, wallpaper, halftone;
print/fabric/knitting/garden/tempo/tank/mirror; recipe,
paint/tiles, travel, pay, tip/split, SRT/VTT, passport
photo, exact-paise money, fuel/electricity/marks, scan look,
SIP/clock/fractions, units, ratio/Roman, amount in words/
percent, colour vision, pattern tester, palettes/gradient,
QR, money/date tools, sharpen, posterize/duotone/sketch/
pixel-art photo ops). Verified absent (searched
`everyday.py`, `image_ops.py`, `life.js`, `image.js`, plus
the wider backend/frontend for rainwater/power bank/bitrate/
typing/LPG/staircase/contact sheet): roof rainwater litres,
LPG cylinder days, stair steps, power-bank phone charges,
video file size, typing speed, rent rise year by year,
contact sheet of photo copies. BMI/shoe-size style tables
again not chosen (health/brand-varying tables would need
guessing). No medical or financial advice: every rainfall,
price, rate, efficiency and rise below is the user's own
entered number — Sangam does the arithmetic and refuses
plainly when the input needed for honesty is missing.

## Landed (all local, deterministic, stateless, no AI)

1. **Rainwater from roof** (`text_tool` action `rainwater`):
   "rain 50 mm on roof 10 ft x 12 ft, collect 80%" → roof
   11.15 m², 557.42 litres on it, 445.93 litres collected
   (1 mm on 1 m² is exactly 1 litre, stated). Without a
   collect percent only the gross figure is given and the
   note asks for the user's own percent instead of guessing
   losses. Splash/leaks/first-flush/full-tank and filtering
   before drinking named; no weather feed, none invented.
2. **LPG cylinder days** (`lpg`): "lpg 14.2 kg, use 300 g
   a day, refill ₹950" → 47.33 days, ₹20.07 a day, ₹602.11
   for 30 days (paise-exact). kg-a-day also accepted.
   Without a refill price, days only. Subsidy/delivery/
   burner efficiency excluded; gas-smell safety line in the
   note.
3. **Stair steps** (`stairs`): "stairs rise 3 m, step
   height 17 cm, tread 25 cm" → 18 equal steps of 16.67 cm,
   4.25 m run (17 treads — the top floor is the last step,
   explained), about 33.69°. Steps round up so risers stay
   equal. Arithmetic only, not a building approval:
   headroom/landing/railing/structure/local rules named for
   the mason/engineer. Out-of-range step/tread sizes refused
   plainly.
4. **Power bank charges** (`powerbank`): "power bank
   20000 mAh, 3.7 V, phone 5000 mAh, 3.85 V, efficiency
   85%" → 74 Wh, 62.9 usable, 3.27 full phone charges.
   Volts are required from both labels because mAh alone
   misleads (stated); without efficiency the figure is named
   "before losses"; bank-only form gives watt-hours.
   Cable/heat/age/use-while-charging excluded in the note.
5. **Video file size** (`video_size`): "video 8 Mbps,
   10 minutes, audio 128 kbps, card 32 GB" → 609.6 MB
   (0.61 GB), 52 such videos fit. Decimal sizes (1 GB =
   1000 MB) stated; variable bitrate, wrapper overhead and
   usable-card-space honesty in the note. Options must be
   in the shown order (audio before card) — out-of-order is
   refused with the example, not silently misread.
6. **Typing speed** (`typing`): "typed 1500 characters in
   5 minutes, 15 errors" → 60 words a minute, 99% accuracy,
   net 59.4. Seconds also accepted; errors above characters
   refused. The 5-characters-a-word convention is stated
   and other tests counting differently is named.
7. **Rent rise** (`rent_rise`): "rent ₹15000 a month, rise
   5% a year, 3 years" → ₹15,000 / ₹15,750 / ₹16,537.50 a
   month, total ₹567,450. Each year's monthly rent is
   rounded to the paise and the total is the sum of the
   rounded years, so parts always add up. Deposit/
   maintenance/brokerage/tax excluded; no view on fair rent.
8. **Contact sheet copies** (`image_ops`): "contact sheet"
   (default 2x2) or "contact sheet 3x2" repeats the photo
   in a grid with an 8 px white cutting gap — several
   copies print on one page and cut apart cleanly. 1–6 each
   way, more than one copy, outside that refused plainly.
   Copies keep full size unless the sheet would pass the
   40 MP weak-laptop bound, in which case each copy shrinks
   evenly, the sheet stays inside the bound, and the method
   says so (12 MP photo at 2x2 proven). Transparency
   flattens on white. Image-tab "Contact sheet copies"
   button; `edit_photo` description updated (same tool,
   approval unchanged). The local-edit refusal text now
   also names contact sheet.

Licence/credit: no external code copied; stdlib (`decimal`,
`math`) + Pillow (HPND, already a dependency).

## Evidence

- Failing-first: `tests/test_p32_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p32creative`): rainwater imperial/metric
  + refusals; LPG days/cost/kg-form + refusals; stairs
  steps/riser/run/angle + refusals; power bank charges/
  before-losses/bank-only + refusals; video size/audio/card
  + refusals; typing wpm/accuracy/seconds + refusals; rent
  rise years/paise + refusals; contact sheet copies/gap/3x1/
  12 MP shrink-inside-bound + refusals; routes (all seven
  actions, unauth refused), agent enums/descriptions,
  password absent from the agent enum, UI labels.
- Neighbours: new + P31–P20 creative + P19/P18 everyday
  **100 passed** (isolated runner); after the contact-sheet
  shrink-bound fix, P32+P31 re-run **18 passed**. Additions
  are in lazy modules (7 select options in life.js, 1 button
  + 1 bind in image.js), so first-load does not grow.
- Chromium probe (Playwright, real browser, fresh scratch
  DB, no provider): register + login, Calendar everyday form
  ran all seven new actions with correct results shown
  (rainwater 445.93 litres, LPG 47.33 days, stairs 18 steps,
  power bank 3.27 charges, video 609.6 MB, typing net 59.4,
  rent total ₹567,450), mobile 390px overflow 0, Image tab
  "Contact sheet copies" on an uploaded photo → "Done via
  local contact sheet (2x2 copies, white cutting gap, each
  copy 90x60)", **11/11 checks, 0 page errors**.
- Gates: node --check clean on both touched JS modules,
  frontend modules **155/155** parse+link
  (`--experimental-vm-modules`), design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (1,329 routes / 111 modules / 183 tables / 155 JS /
  555 test files), ruff on touched backend + new test
  **198 = base 198** (no findings in added ranges; new test
  file itself clean).
- Extra edge probes (manual, same venv): 100 mm on a
  20x15 ft roof → 2,787.09 litres; 19 kg LPG at 500 g/day,
  ₹1,800 refill → 38 days, ₹47.37/day; imperial stairs
  (10 ft rise, 7 inch step, 10 inch tread) → 18 steps of
  16.93 cm, 4.32 m run; power bank with efficiency but no
  phone → usable Wh; 0.5 Mbps 2-hour video + 64 kbps audio
  → 507.6 MB; 0 errors → 100% accuracy; 0% rent rise, 1
  year → ₹240,000. Out-of-order options (efficiency before
  volts, card before audio) refused with the example. The
  edge probe caught the contact-sheet shrink overshooting
  the 40 MP bound by 356 pixels (fixed gap does not scale);
  fixed and pinned by the 12 MP test above.

## Honest leftovers

- Rainwater is volume arithmetic from entered rainfall and
  roof size: roof slope/material, gutter capacity and water
  quality need local judgement (note says so).
- LPG days are only as good as the entered daily use; no
  burner-level modelling, no price/subsidy feed.
- Stairs give equal risers and floor run only: headroom,
  landing turns, winders, railing and structure are the
  mason/engineer's, and local rules govern.
- Power-bank charges assume the label mAh/volts are honest;
  real capacity, cable and phone charging curves differ.
- Video size assumes a steady entered bitrate; variable
  bitrate recording makes real files differ (note says so).
- Typing speed uses the 5-characters-a-word convention;
  a specific exam's counting rule may differ.
- Rent rise is the entered rise compounded yearly; what an
  agreement permits is not checked.
- Contact sheet repeats one photo only (not a sheet of
  different photos), gap is a fixed 8 px, and copies shrink
  on very large photos to stay inside the device bound
  (method says so); proven on synthetic photos in Chromium,
  not a real print.
