# P31-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-16)

Branch `p31-creative`, base `eff22c31` (white-box/black-box
verification + refinement record). Counts 729/4/0 unchanged;
language held; flagged (voice cloning/FaceSwap/analytics/OS
tweaking) untouched — voice cloning and FaceSwap explicitly
not built; local only, no push/packaging, coordinator merges.
No new route, tool, table or Alembic revision: everything
rides existing surfaces (`POST /everyday/text`,
`POST /image/edit` vocabulary, `everyday_tool`/`edit_photo`
agent tools, lazy frontend modules), so route/tool/table
shape and ARCHITECTURE.md are unchanged (+1 test file).
DESIGN.md followed: plain labels first ("Concrete mix",
"Solar panel", "Drawing grid"), no new visual language.
Approval rules preserved: `everyday_tool` stays read-only
pure compute; `edit_photo` still requires approval and saves
a copy, original unchanged.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the
P30 record and earlier (unit price, shop margin, cash,
inverter, download, bricks, wallpaper, halftone; print/
fabric/knitting/garden/tempo/tank/mirror; recipe, paint/
tiles, travel, pay, tip/split, SRT/VTT, passport photo,
exact-paise money, fuel/electricity/marks, scan look, SIP/
clock/fractions, units, ratio/Roman, amount in words/
percent, colour vision, pattern tester, palettes/gradient,
QR, money/date tools, posterize/duotone/sketch/pixel-art
photo ops). Verified absent (searched `everyday.py`,
`image_ops.py`, `life.js`, `image.js`): concrete mix
materials, solar panel yield, one-appliance running cost,
seed/fertiliser field amounts, shopping-list total, plain
number summary, music scale/chord notes, drawing grid over
a photo. BMI/shoe-size style tables again not chosen
(health/brand-varying tables would need guessing). No
medical or financial advice: every rate, ratio, sun-hour
figure and price below is the user's own entered number —
Sangam does the arithmetic and refuses plainly when the
input needed for honesty is missing.

## Landed (all local, deterministic, stateless, no AI)

1. **Concrete mix** (`text_tool` action `concrete`):
   "concrete 10 ft x 9 ft x 4 inch, mix 1:2:3" → 0.85 m³
   wet, 7 cement bags (6.23 before rounding up), 0.44 m³
   sand, 0.65 m³ stone. Dry volume 1.54× wet and a 50 kg
   bag as 0.035 m³ are stated in the note, not hidden. The
   mix ratio is the user's (must start 1 part cement, like
   1:2:3 — Sangam will not choose a grade); water, steel,
   shuttering and wastage excluded; no strength promised;
   engineer advised for roof/load-bearing work.
2. **Solar panel** (`solar`): "solar 1 kW, 5 sun hours,
   efficiency 80%" → 4 units a day, ~120 in 30 days;
   ", load 200 W" → about 800 W at full sun, 600 W spare
   (shortfall named when the load is bigger). Sun hours are
   the user's — no weather feed, none invented; without
   efficiency the answer is named "before losses". Weather,
   shade, dust, angle, season, inverter/battery losses,
   subsidy and tariff excluded in the note.
3. **Appliance cost** (`appliance`): "appliance 75 W,
   10 hours a day, 30 days, ₹7.50 per unit" → 22.5 units,
   ₹168.75. Without a price, units only and the note asks
   for the bill's per-unit price instead of inventing a
   tariff. Slab rates/fixed charges/tax excluded; label
   watts are a maximum and fridge/AC cycling named.
4. **Seed & fertiliser** (`field`): "seed 10 kg per acre,
   field 2 acre" → 20 kg; hectare↔acre exact (1 acre =
   4046.8564224 m², so 10 kg/acre over 1 hectare = 24.71
   kg); ", bag 45 kg" → bags rounded up. "urea 46%
   nitrogen, want 46 kg nitrogen" → 100 kg of urea;
   mismatched nutrient refused. Dose is never decided:
   packet/soil-test/local agriculture advice named in the
   note every time.
5. **Shopping list total** (`list_total`): "rice 2 x ₹60,
   dal ₹120, oil 1.5 x ₹140" → ₹450 with per-item lines.
   Each line rounded to the paise, total is the sum of the
   rounded lines (parts always add to the total); Indian
   comma amounts (₹1,250) parse correctly; tax/delivery/
   discounts excluded unless entered as items.
6. **Number summary** (`numbers`): "4, 8, 15, 16, 23, 42"
   → total 108, average 18, middle 15.5, smallest 4,
   largest 42, most common none repeats. Exact Decimal;
   thousand-comma numbers ("1,000 2,500") read correctly;
   words refused by name; note explains average vs middle
   in plain words.
7. **Music scale & chord** (`music`): "C major scale" →
   C D E F G A B plus sargam (Sa Re Ga Ma Pa Dha Ni);
   "A minor scale" → natural minor with komal Ga/Dha/Ni
   named; "G major chord" → G B D. Spelling follows letter
   order, so F# major correctly ends on E# and Db major
   uses flats — explained in the note, not hidden.
8. **Drawing grid photo** (`image_ops`): "drawing grid"
   (default 3x3) or "grid 4x2" draws evenly spaced white
   lines with a dark edge over the unchanged-size photo —
   the copy-by-squares aid for drawing from a photo, and
   visible on light and dark photos alike. 2–12 squares
   each way, outside that refused plainly; transparency
   flattens on white. Image-tab "Drawing grid" button;
   `edit_photo` description updated (same tool, approval
   unchanged). The local-edit refusal text now also names
   halftone (P30) alongside drawing grid.

Licence/credit: no external code copied; stdlib (`decimal`,
`collections`) + Pillow (HPND, already a dependency).
Concrete 1.54 dry-volume factor and 0.035 m³/bag are the
standard site rules, stated in the output note.

## Evidence

- Failing-first: `tests/test_p31_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p31cre`): concrete imperial/metric +
  refusals; solar yield/before-losses/load spare +
  refusals; appliance cost/units-only + refusals; field
  acre/hectare/bags/nutrient + refusals; list total/paise
  + refusals; number summary/repeats + refusals; music
  major/minor/sharp spelling/chords + refusals; drawing
  grid lines/size/4x2 + refusals; routes (all seven
  actions, unauth refused), agent enums/descriptions, UI
  labels.
- Neighbours: new + P30–P20 creative + P19/P18 everyday
  **91 passed** (isolated runner). Additions are in lazy
  modules (7 select options in life.js, 1 button + 1 bind
  in image.js), so first-load does not grow.
- Chromium probe (real browser, fresh scratch DB, no
  provider): login, Calendar everyday form ran all seven
  new actions with correct results shown (concrete 7 bags,
  solar 4 units, appliance ₹168.75, field 20 kg, list
  ₹240, numbers average 18, music sargam), mobile 390px
  overflow 0, Image tab "Drawing grid" on an uploaded
  photo → "Done via local drawing grid (3x3 squares over
  the photo, size unchanged)", **0 page errors**.
- Gates: node --check clean on both touched JS modules,
  frontend modules **155/155** parse+link, design-slop
  **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0, ruff on
  touched backend + new test **198 = base 198** (new test
  file itself clean).
- Extra edge probes (manual, same venv): 1:1.5:3 mix →
  12 bags; solar load bigger than peak → 87.5 W short
  named; 100 W always-on for a year → 876 units/₹7,008;
  fertiliser per-hectare over acres → 80.94 kg; DAP
  nutrient maths; list with ₹1,250 comma amount → ₹1,945
  exact; thousand-comma numbers; Db major flats, Eb major
  chord, B minor chord all spelled right; mismatched
  nutrient refused. Solar options must be in the shown
  order (efficiency before load) — out-of-order is refused
  with the example, not silently misread.

## Honest leftovers

- Concrete is volume arithmetic from the entered ratio:
  aggregate moisture/bulking beyond the stated 1.54 factor,
  water-cement ratio, curing and actual strength need the
  mason/engineer (note says so).
- Solar yield is only as good as entered sun hours and
  efficiency; no location/weather lookup, no battery or
  inverter sizing, no subsidy/tariff advice.
- Appliance cost uses one flat entered price; slab billing
  and duty cycling make real bills differ (note says so).
- Field amounts never decide a dose; soil, crop variety
  and local advice govern (note says so).
- List total has no discount/tax lines unless entered as
  items; negative lines are not supported.
- Number summary is descriptive only (no spread/standard
  deviation — plain words first, by choice).
- Music is Western major/natural-minor spelling plus
  sargam names; raga aroha/avaroha and other modes are not
  modelled.
- Drawing grid lines are burned into the saved copy (the
  original is untouched, as with every local edit); proven
  on a synthetic photo in Chromium, not a real phone photo
  or print.
