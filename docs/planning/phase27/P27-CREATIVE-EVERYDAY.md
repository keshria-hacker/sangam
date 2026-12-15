# P27-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `p27-creative`, base `3f3b5b2d` (Phase 26 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning
explicitly not built; local only, no push/packaging/white-box,
coordinator merges. No new route, tool, table or Alembic revision:
everything rides existing surfaces (`POST /everyday/money`,
`POST /everyday/text`, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules),
so route/tool/table shape and ARCHITECTURE.md are unchanged
(test files 513 → 514). DESIGN.md followed: plain labels first
("Fuel & mileage (450 km in 15 litres)", "Electricity (250 units
at ₹7.50)", "Marks & attendance (450/500)", "Scan look"), no new
visual language.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: P26 SIP/clock/fractions/
warmer-cooler; P25 Indian/binary/spoon units + height, ratio,
Roman, fix-dull/trim-plain-edges; P24 amount in words, percent,
subtitle check, sketch/posterize; P23 units, duotone/vignette,
WebVTT + subtitle shift, working days, readability; P22 colour
vision, .srt, pattern tester, photo details, watermark; P21
photo colours, gradient, rounded/fit, transcript tidy, contact
extraction; P20 palettes/tints/shades, sepia/invert/border,
speakable, encode/hash/compare; QR maker; money (loan/interest/
GST/discount/currency) and date tools.

**Probe found a real defect first:** money maths used float +
`round()` (banker's rounding), so parts did not add to totals —
GST on ₹10.15 at 10% showed tax 1.01 and total 11.17
(10.15 + 1.01 ≠ 11.17); discount showed saved 1.01 + total 9.13
≠ 10.15; EMI ₹8,791.59 × 12 ≠ total paid ₹105,499.06. A person
checking a bill with a calculator catches this. Verified absent
(searched backend + frontend): fuel/mileage or trip cost,
electricity units/cost, marks/attendance, scan-look photo.

## Landed (all local, deterministic, stateless, no AI)

1. **Money exact to the paise** (`money_tool`, all actions):
   exact `Decimal` from the entered value, half-up rounding
   once, totals are sums of the rounded parts — GST add/remove
   base + tax = total, discount saved + total = price, EMI
   rounded to paise first so EMI × months = total paid and
   total − principal = interest, yearly paid-so-far agrees,
   currency/interest/SIP likewise. Notes now say a bank may
   adjust the last EMI payment by paise and deposits may
   compound quarterly. 900-case random sweep: parts sum exactly
   every time.
2. **Fuel & mileage** (`text_tool` action `fuel`): "450 km in
   15 litres" → 30 km/litre (3.33 L/100 km); "450 km at 15 km/l,
   petrol ₹105/litre" → 30 litres, ₹3,150.00; "₹2000 at
   ₹105/litre, 15 km/l" → 19.05 litres, about 285.71 km. Price
   only as entered — no live fuel price invented; mileage
   variation named. Agent-drivable; Everyday-tools option added.
3. **Electricity** (`text_tool` action `electricity`): "250
   units at ₹7.50 per unit" → ₹1,875.00; "75 W for 10 hours a
   day for 30 days at ₹7.50/unit" → 22.5 units, ₹168.75;
   "1.5 kW for 8 hours" → 12 units. Honest exclusions stated:
   slab rates, fixed charges and taxes vary by state/connection
   and are not included; watts are the label (nameplate) figure
   and cycling appliances (AC/fridge) usually use less.
4. **Marks & attendance** (`text_tool` action `marks`):
   "85/100, 42/50, 78/100" → 205/250 = 82%; "85, 90, 78, 92" →
   total/average only (no maximum given, no percent invented);
   "attended 68 of 80, need 75%" → can miss 10 more; "attended
   50 of 80, need 75%" → attend next 40 in a row (exact
   `Fraction` ceil/floor maths, boundary-exact at 60/80 = 75%
   → can miss 0); 100% after a miss refused as not possible,
   plainly. Rounding/leave rules of the institution named as
   theirs to check.
5. **Scan look photo** (`image_ops`): "scan look" / "make it
   look like a document scan" turns a dull phone photo of notes
   or a receipt into clean black on white (grey, auto-contrast,
   Otsu threshold from the picture's own histogram — no OCR or
   AI claimed; transparency flattens on white like sepia).
   Image-tab "Scan look" button; `edit_photo` description
   updated (same tool, approval unchanged).

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) + Pillow (HPND, already a dependency). Otsu
thresholding is the standard 1979 histogram method, implemented
here from the definition.

## Evidence

- Failing-first: `tests/test_p27_creative_everyday.py` **6
  failed** pre-fix (incl. GST tax 1.01 ≠ 1.02 at the route) →
  **6 passed** post-fix (isolated runner, scratch
  `/dev/shm/p27cre`): money parts-sum/half-up/EMI/interest/
  currency exactness; fuel mileage/trip/budget + refusals;
  electricity bill/appliance/kW + slab/nameplate honesty +
  refusals; marks percent/average-only/attendance can-miss/
  must-attend/boundary/impossible-100% + refusals; scan look
  paper→white, writing→black, over-wordy instruction refused;
  routes (money, fuel, electricity, marks, unauth refused),
  agent enums/descriptions, UI labels.
- Neighbours: new + P26–P20 creative + P19/P18 everyday **57
  passed**; tool-result-schemas + frontend-perf + P14/P12 perf
  (first-load budget) **34 passed** — additions are in lazy
  modules (3 select options in life.js, 1 button + 1 bind in
  image.js), so first-load does not grow.
- Gates: node --check clean on both touched JS modules,
  frontend modules **155/155** parse+link
  (`node --experimental-vm-modules`), design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch` exit 0
  (1,327 routes / 111 modules / 182 tables / Alembic 66
  unchanged; test files 514 = +1 new), ruff on touched backend +
  new test **198 = base 198** (new test file clean; three
  findings the batch first added were fixed, not waived).
- Extra edge probes (manual, same venv): 900-case money sweep
  parts-sum exact; attendance at exactly 74.5% needed → can
  miss 0; "1,200 km in 60 litres"; 0.75 kW × 2.5 h = 1.875
  units shown to 3 dp so the cost arithmetic checks; flat
  white/black/grey photos through scan look stay sane.

## Honest leftovers

- Money is exact arithmetic on entered figures, not bank
  truth: floating rates, fees, quarterly compounding, day-count
  and last-payment adjustments still differ by lender (notes
  say so). Interest keeps the yearly-compounding shape.
- Fuel is one mileage figure: no city/highway split, no
  partial-fill (tank-to-tank) tracking, price never fetched.
- Electricity is a flat entered rate: no slab tables (they vary
  by state, connection type and month — a wrong built-in slab
  would be worse than the stated exclusion), no fixed charge/
  duty/subsidy, nameplate watts only.
- Marks has no grade bands or CGPA (they vary by board/
  university — refused by omission rather than guessed);
  attendance counts classes as entered, institution rounding
  not modelled.
- Scan look is one fixed threshold method: shadowed/crumpled
  pages can still lose faint pencil; it does not straighten
  perspective or read text (no OCR claimed).
- Live voice engines unexercised (no engine here); photo work
  is proven on synthetic images, not a real phone photo.
