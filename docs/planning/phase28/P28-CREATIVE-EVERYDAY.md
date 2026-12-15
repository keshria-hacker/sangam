# P28-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `p28-creative`, base `0243ff00` (Phase 27 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning
explicitly not built; local only, no push/packaging/white-box,
coordinator merges. No new route, tool, table or Alembic revision:
everything rides existing surfaces (`POST /everyday/text`,
`POST /image/edit` vocabulary, `everyday_tool`/`edit_photo`
agent tools, lazy frontend modules), so route/tool/table shape
and ARCHITECTURE.md are unchanged (test files 519 → 520).
DESIGN.md followed: plain labels first ("Recipe scaling (serves
4 to 6)", "Paint & tiles (room 12 ft x 10 ft)", "Passport size"),
no new visual language.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the P27
record (exact-paise money, fuel/mileage, electricity,
marks/attendance, scan look) and earlier (SIP/clock/fractions,
units/ratio/Roman, amount in words/percent/subtitle check,
colour vision/.srt/pattern tester/photo details/watermark,
palettes/gradient, QR, money and date tools, subtitle make/
shift/check). Verified absent (searched backend + frontend):
recipe scaling, paint/tiles home maths, travel speed/time/
distance, pay conversion, tip + split, subtitle .srt ↔ .vtt
conversion, passport-size photo.

## Landed (all local, deterministic, stateless, no AI)

1. **Recipe scaling** (`text_tool` action `recipe`):
   "serves 4 to 6: 200 g flour, 2 eggs, 1/2 tsp salt, 1.5 cups
   milk" → 300 g, 3 eggs, 3/4 tsp, 2 1/4 cups — exact
   `Fraction` maths, mixed numbers and ranges ("2-3 chillies"
   halved → "1-1 1/2") scaled at both ends; "double:"/"half:"/
   "triple:"/"for 8 instead of 4:" likewise. A line with no
   quantity ("salt to taste") is kept word for word and counted
   in the note, never given an invented amount; cooking time
   and pan size named as not scaling the same way.
2. **Paint & tiles** (`text_tool` action `home`): "room 12 ft
   x 10 ft, height 9 ft, paint covers 100 sq ft per litre, 2
   coats" → 396 sq ft walls, 7.92 litres; optional "minus 40
   sq ft for doors and windows" and "include ceiling"; "floor
   12 ft x 10 ft, tile 2 ft x 2 ft, 10% extra, 8 per box" →
   33 tiles, 5 boxes (exact Decimal, counts rounded up, feet
   or metres converted exactly). Coverage is only the figure
   on the user's tin; openings/grout/cutting honesty in notes.
3. **Travel speed & time** (`text_tool` action `travel`):
   "120 km in 2 hours 30 minutes" → 48 km/h average + pace per
   km; "120 km at 60 km/h" → 2 hours; "60 km/h for 45 minutes"
   → 45 km; miles/mph converted with the exact mile
   (1.609344 km). Average-over-the-whole-time honesty stated.
4. **Pay** (`text_tool` action `pay`): "₹6,00,000 a year" /
   "₹6 lakh a year" → ₹50,000 a month; "₹500 an hour, 8 hours
   a day, 22 days a month" → daily/monthly/yearly; reverse
   "₹50,000 a month, 22 days a month, 8 hours a day" → per
   day/hour, exact Decimal paise, lakh/crore understood.
   Gross only: in-hand/take-home and CTC are refused plainly
   (income tax, PF and employer costs differ per person and
   company — not guessed), note says check the payslip.
5. **Tip & split** (`text_tool` action `tip`): "₹1,250 bill,
   10% tip, split 4" → ₹1,375 total, ₹343.75 each; fixed tip
   and no-tip forms too. Shares are exact paise and always
   add to the total — when it does not divide evenly the
   first people pay one paise more, named in the note
   (₹110 split 3 → 36.67/36.67/36.66).
6. **Convert subtitles** (`text_tool` action
   `subtitle_convert`, mode `vtt`/`srt`, otherwise converts to
   the other format): paste .srt → WebVTT or back, words and
   timings carried exactly (",5" correctly read as 500 ms);
   cue numbers/identifiers and timing settings named as not
   carried.
7. **Passport size photo** (`image_ops`): "passport size" /
   "make it passport size" centre-crops to 35×45 mm shape at
   413×531 px (300 dpi) for forms/print shops. Size only —
   background unchanged, no face detection claimed, method
   says check the face is in the middle and offices set their
   own rules; a small photo is enlarged and says it may look
   soft; "passport size with blue background" refused, not
   faked. Image-tab "Passport size" button; `edit_photo`
   description updated (same tool, approval unchanged).

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) + Pillow (HPND, already a dependency).

## Evidence

- Failing-first: `tests/test_p28_creative_everyday.py` **8
  failed** pre-fix → **8 passed** post-fix (isolated runner,
  scratch `/dev/shm/p28cre`): recipe exact fractions/range/
  unchanged lines + refusals; paint litres/openings/ceiling,
  tiles extra/boxes + refusals; travel speed/pace/time/
  distance/miles + refusals; pay year/lakh/hourly/reverse/
  daily + in-hand/CTC refusals; tip even/odd-paise/no-tip/
  fixed shares summing exactly + refusals; subtitle convert
  both ways + 500 ms reading + auto direction; passport
  413×531 centre crop, background honesty, over-wordy
  instruction refused; routes (all six actions, unauth
  refused), agent enums/descriptions, UI labels.
- Neighbours: new + P27–P20 creative + P19/P18 everyday **65
  passed** (isolated runner). Additions are in lazy modules
  (6 select options + 1 mode option in life.js, 1 button + 1
  bind in image.js), so first-load does not grow.
- Gates: node --check clean on both touched JS modules,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0 (1,327 routes /
  111 modules / 182 tables / Alembic 66 unchanged; test files
  520 = +1 new), ruff on touched backend + new test **198 =
  base 198** (new test file clean; the batch's first findings
  — one undefined annotation, complexity on the new job
  tables — fixed/annotated in the house style, not waived
  silently).
- Extra edge probes (manual, same venv): 500-case tip sweep —
  shares sum to the total every time; "triple: 1/3 cup" → 1
  cup exactly; metre tiles; marathon pace; ₹1.5 crore a year;
  hours/openings/1-0-quantity refusals; passport on small
  (100×80, softness named), tall and exact-size photos all →
  413×531.

## Honest leftovers

- Recipe scaling is quantity maths only: cooking time, pan
  size, seasoning-to-taste and egg-size judgement stay the
  cook's (note says so); quantities must lead each ingredient.
- Paint is area ÷ entered coverage: wall roughness, primer,
  colour-change coats and tin sizes are not modelled; tiles
  are area-counted, layout/cutting pattern not planned.
- Travel is one average speed: no route, traffic or stop
  planning; pay is gross arithmetic only — no tax/PF/in-hand
  (refused, not approximated).
- Subtitle conversion carries words/timings only: styling,
  positions and cue names are dropped (note says so).
- Passport size is a centre crop, not a studio photo: face
  position, background colour and each office's rules must
  still be checked by the person; proven on synthetic images,
  not a real phone photo.
