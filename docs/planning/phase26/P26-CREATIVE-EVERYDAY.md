# P26-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `phase26/creative`, base `7a962790` (Phase 25 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning
explicitly not built; local only, no push/packaging/white-box,
coordinator merges. No new route, tool, table or Alembic revision:
everything rides existing surfaces (`POST /everyday/money`,
`POST /everyday/text`, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules),
so route/tool/table shape and ARCHITECTURE.md are unchanged.
DESIGN.md followed: plain labels first ("Monthly saving estimate
(SIP)", "Time between / add time (9:30 to 17:45)", "Fractions
(3/4 + 1/6)", "Warmer"/"Cooler"), no new visual language.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P25 Indian/binary/spoon
units + height, ratio/picture size, Roman numerals, fix-dull/
trim-plain-edges; P24 amount in words, percent, subtitle check,
pencil sketch/posterize; P23 units, duotone/vignette, WebVTT +
subtitle shift, working days, readability; P22 colour-vision,
.srt, pattern tester, photo details, watermark; P21 photo
colours, gradient, rounded/fit, transcript tidy, contact
extraction; P20 palettes/tints/shades, sepia/invert/border,
speakable, encode/hash/compare; QR maker; money (loan/interest/
GST/discount/currency) and date tools. Verified absent (searched
backend + frontend): a monthly-saving estimate, clock/time maths,
fraction maths, and warmer/cooler photo finishing. No BMI/epoch/
SIP/tip/fuel tool exists anywhere in the app.

## Landed (all local, deterministic, stateless, no AI)

1. **Monthly saving estimate** (`money_tool` action `sip`):
   amount a month + expected return + months → put-in total,
   estimated value, estimated gain. Exact `Decimal` annuity-due
   maths (deposit at the start of each month, monthly
   compounding, paise rounding half-up): ₹5,000/month at 12% for
   120 months → put in 600,000.00, estimated 1,161,695.38. The
   note says plainly it is an estimate, not guaranteed, with tax/
   fees/inflation excluded and bank RD rules possibly differing.
   Zero return is just the deposits added up. Agent-drivable via
   `everyday_tool` money actions; Everyday-tools select option
   added (existing result line + note carry the answer).
2. **Clock time maths** (`text_tool` action `time_calc`):
   "9:30 to 17:45" → 8 hours 15 minutes (495 minutes);
   "9:30 am to 5:45 pm" works, 12 am/pm edges correct;
   "22:00 to 06:00" counts forward overnight and says next day;
   "9:30 + 2h 15m", "23:30 + 1h" → 00:30 next day,
   "00:15 - 45 minutes" → 23:30 previous day. Impossible clock
   times (25:00, 9:75, 13:00 pm) refused plainly. Exact integer
   seconds. Agent-drivable.
3. **Fractions** (`text_tool` action `fraction`): "12/18" → 2/3,
   "3/4 + 1/6" → 11/12, mixed numbers ("1 1/2 + 2 3/4" →
   4 1/4, improper form beside it), × and ÷, "0.75 to fraction"
   → 3/4, "12.5% to fraction" → 1/8. Exact `Fraction` maths; a
   repeating decimal (2/3) is rounded and marked ≈, a terminating
   one is shown in full and unmarked. Zero denominators and
   dividing by zero refused plainly. Agent-drivable.
4. **Warmer / cooler photo** (`image_ops`): `warmer`/`cooler`
   (also "make it warmer", "warm photo") apply gentle red/blue
   channel gains — the tube-light-too-blue / indoor-too-orange
   phone-photo fix — keeping the colours (unlike sepia, which
   re-tones the whole picture) and keeping transparency exactly.
   Image-tab buttons added; `edit_photo` description updated
   (same tool, approval unchanged).

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) + Pillow (HPND, already a dependency). The SIP
formula is the standard annuity-due future-value formula.

## Evidence

- Failing-first: `tests/test_p26_creative_everyday.py` 5 failed
  pre-fix (`sip` action refused) → **5 passed** post-fix
  (isolated runner, scratch `/dev/shm/p26creative`): SIP exact
  Decimal cross-check, zero-return, one-month, bad-input
  refusals; clock span/am-pm/12-edges/overnight/same-time/add/
  subtract/day-rollover both ways + refusals; fraction simplify/
  add/mixed/multiply/divide/subtract/decimal/percent + zero and
  too-large refusals; warmer/cooler channel direction with
  transparency kept, over-wordy instruction refused; routes
  (sip, time_calc, fraction, unauth refused), agent enums/
  descriptions, UI labels.
- Neighbours: new + P25+P24+P23+P22+P21+P20 creative **37
  passed**; tool-result-schemas + frontend-perf **23 passed**;
  new + P14/P12 perf (first-load budget <455,000 B gz) **16
  passed** — additions are in lazy modules (3 select options in
  life.js, 2 buttons + 2 binds in image.js), so first-load does
  not grow.
- Gates: node --check clean on both touched JS modules, frontend
  modules **155/155** parse+link, design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch` exit 0
  (1,327 routes / 111 modules / 182 tables / Alembic 66
  unchanged; test files 507 = +1 new), ruff on touched backend +
  new test **198 vs 201 base** (new test file clean; the
  money_tool job-table noqa also covers its pre-existing
  complexity findings).
- Extra edge probes (manual, same venv): seconds-level span
  (9:30:15 → 9:31:00 = 45 seconds), 1/2048 exact decimal shown
  in full (0.00048828125, not rounded-and-claimed-exact),
  negative mixed fraction, "2/3 x 3/4", bare "9:30 +" and
  "1/2 +" refused. Probe caught one wording wart fixed before
  commit: a sub-minute span read "0 minutes 45 seconds".

## Honest leftovers

- Monthly saving is one shape: fixed monthly amount, fixed
  expected return, monthly compounding. Step-up SIPs, yearly
  deposits, tax (LTCG/exit load) and inflation-adjusted value
  are not covered; the note says estimate-only.
- Clock maths is time-of-day only: no dates, no time zones, no
  duration-plus-duration sums; an end earlier than the start is
  always read as next day (stated), never same-day backwards.
- Fractions take one operation at a time (no chained
  "1/2 + 1/3 + 1/4" or brackets) and whole/mixed/fraction
  operands only.
- Warmer/cooler is one fixed strength each; it is a colour-
  balance nudge, not true white-balance recovery — a photo with
  no neutral reference cannot be perfectly corrected, and the
  method string claims only "colour balance".
- Live voice engines unexercised (no engine here); photo work
  is proven on synthetic images, not a real phone photo.
