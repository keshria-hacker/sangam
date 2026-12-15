# P30-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `p30-creative`, base `7ae922bd` (Phase 29 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning and
FaceSwap explicitly not built; local only, no push/packaging/
white-box/black-box, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules),
so route/tool/table shape and ARCHITECTURE.md are unchanged
(test files 534 → 535). DESIGN.md followed: plain labels first
("Unit price (₹99 for 400 g vs ₹230 for 1 kg)", "Cash change",
"Newspaper dots"), no new visual language.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the P29
record (print/fabric/knitting/garden/tempo/tank/mirror) and
earlier (recipe scaling, paint/tiles, travel, pay, tip/split,
SRT/VTT, passport photo, exact-paise money, fuel/electricity/
marks, scan look, SIP/clock/fractions, units incl. acre/gunta
with bigha refused, ratio/Roman, amount in words/percent,
colour vision, pattern tester, palettes/gradient, QR,
money/date tools, posterize/duotone/sketch/pixel-art photo
ops). Verified absent (searched `everyday.py`, `image_ops.py`,
`life.js`, `image.js`): pack unit-price comparison, shop
margin/markup/break-even, cash change into notes, inverter
battery hours, download time, brick-wall count, wallpaper
rolls, halftone dots. BMI/shoe-size style tables again not
chosen (health/brand-varying tables would need guessing).

## Landed (all local, deterministic, stateless, no AI)

1. **Unit price** (`text_tool` action `unit_price`):
   "₹99 for 400 g vs ₹230 for 1 kg" → ₹247.50 vs ₹230 a kg,
   second pack cheaper by 7.07%; one pack gives per-kg and
   per-100 g (₹24.75); litres and pieces likewise; equal packs
   named equal. Exact Decimal, paise-shown; comparing weight
   with liquid/pieces refused plainly; quality/freshness
   excluded in the note.
2. **Shop margin & break-even** (`shop`): "cost ₹80, sell
   ₹100" → profit ₹20, margin 20%, markup 25% (note keeps the
   classic mix-up apart); "cost ₹80, want 20% margin" → sell
   ₹100 (100%+ margin refused as impossible, markup suggested);
   "fixed ₹10,000 a month, price ₹100, cost ₹80 each" →
   break-even 500 sales (667 when the division is fractional,
   rounded up); price at/below cost refused. Tax/delivery/card
   fees excluded in the note.
3. **Cash change** (`cash`): "bill ₹763, paid ₹2,000" →
   ₹1,237 as 2×₹500, 1×₹200, 1×₹20, 1×₹10, 1×₹5, 1×₹2;
   "break ₹1,237.50 into notes" adds the 50-paise coin;
   parts sum exactly to the change. Withdrawn ₹2,000 note
   never used (note says so); amounts needing coins under
   50 paise refused plainly; underpayment named with the
   amount still to pay.
4. **Inverter battery** (`inverter`): "battery 150 Ah, 12 V,
   load 200 W" → 1,800 watt-hours, 9 hours before losses;
   ", efficiency 80%" → 7.2 hours; "2 batteries …" doubles
   exactly. Note: real backup is less (inverter losses, old
   battery, not draining fully, motor start surge).
5. **Download time** (`download`): "2 GB at 50 Mbps" →
   320 seconds (5 minutes 20 seconds); "50 Mbps for
   10 minutes" → about 3.75 GB. Decimal data units as the
   units tool states; bits-vs-bytes counted and explained;
   MBps input refused with the 8× warning instead of being
   silently misread; real-speed/overhead honesty in the note.
6. **Bricks for a wall** (`bricks`): "wall 10 ft long, 9 ft
   high, brick 9 x 4.5 x 3 inch, mortar 10 mm" → 407 bricks
   (face-module area maths, rounded up); ", 5% extra" → 428;
   ", 2 layers" → 814; metric "brick 190 x 90 x 90 mm" exact
   (375 for 3 m × 2.5 m). Doors/windows/corners/plaster
   excluded in the note, mason check advised.
7. **Wallpaper rolls** (`wallpaper`): "wall 12 ft wide, 9 ft
   high, roll 53 cm wide, 10 m long" → 7 strips, 3 strips a
   roll, 3 rolls; ", pattern repeat 64 cm" cuts each strip
   at 3.2 m so the pattern lines up (modelled, not ignored);
   a strip longer than the roll refused. Doors/windows and
   trimming excluded; same-batch shade advice in the note.
8. **Newspaper dots photo** (`image_ops`): "halftone" /
   "newspaper dots" turns a photo into black dots on white,
   bigger where darker — poster look that prints on a plain
   black-and-white printer. Bounded dot grid (~160 across) so
   a big photo stays cheap on a weak laptop; transparency
   flattens on white; over-wordy instructions refused.
   Image-tab "Newspaper dots" button; `edit_photo`
   description updated (same tool, approval unchanged).

Licence/credit: no external code copied; stdlib (`decimal`)
+ Pillow (HPND, already a dependency). Indian note/coin
denominations as in circulation (₹500–₹1, 50 paise).

## Evidence

- Failing-first: `tests/test_p30_creative_everyday.py` **9
  failed** pre-fix → **9 passed** post-fix (isolated runner,
  scratch `/dev/shm/p30cre`): unit-price compare/single/
  liquid/pieces/equal + refusals; margin/markup/loss/want/
  break-even exact + fractional + refusals; cash change/
  exact/50-paise parts-sum + refusals; inverter ideal/
  efficiency/two-battery + refusals; download forward/
  reverse + MBps refusal; bricks imperial/metric/extra/
  layers + refusals; wallpaper strips/repeat + refusals;
  halftone dot centre white corner/light half, alias,
  over-wordy refused; routes (all seven actions, unauth
  refused), agent enums/descriptions, UI labels.
- Neighbours: new + P29–P20 creative + P19/P18 everyday
  **82 passed** (isolated runner). Additions are in lazy
  modules (7 select options in life.js, 1 button + 1 bind in
  image.js), so first-load does not grow.
- Gates: node --check clean on both touched JS modules,
  frontend modules **155/155** parse+link
  (`node --experimental-vm-modules`), design-slop **0 FAIL /
  1 deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (111 route modules / 182 tables unchanged; test
  files 535 = +1 new), ruff on touched backend + new test
  **198 = base 198**.
- Extra edge probes (manual, same venv): ₹45/250 g vs
  ₹170/kg → 5.56% saving; 30% margin on ₹33 → ₹47.14;
  break ₹2,999 parts sum exact; 100 Ah 24 V at 85% →
  5.1 hours; 1.5 GB at 100 Mbps → 2 minutes; 10 Mbps for
  2 hours → 9 GB; metric wallpaper repeat strip 2.88 m.
  (Two probe findings fixed before commit: mm brick sizes
  now accepted, Mbps capitalisation in output.)

## Honest leftovers

- Unit price compares price per amount only: quality,
  freshness, wastage and offers/coupons are not modelled.
- Shop maths excludes tax, delivery, card fees, returns and
  unsold stock; break-even assumes every sale is at the
  entered price/cost.
- Cash assumes the notes/coins exist in the till; only
  denominations down to 50 paise are modelled.
- Inverter hours are arithmetic from the label: battery age,
  temperature, discharge rate and surge loads make real
  backup shorter (note says so); no wiring/safety advice.
- Download time assumes the entered speed holds throughout;
  no live speed test is run.
- Bricks are area arithmetic: openings, corners, bonding
  pattern, plaster and actual brick size variation need the
  mason's judgement (note says so).
- Wallpaper excludes doors/windows, trimming and paste;
  pattern matching beyond whole-repeat strip length (e.g.
  half-drop) is not modelled.
- Halftone is a fixed dot grid: proven on synthetic images,
  not a real phone photo or a real printer.
