# P25-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `phase25/creative`, base `728c9ff1` (Phase 24 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning
explicitly not built; local only, no push/packaging/white-box,
coordinator merges. No new route, tool, table or Alembic revision:
everything rides existing surfaces (`POST /everyday/text`,
`POST /image/edit` vocabulary, `everyday_tool`/`edit_photo` agent
tools, lazy frontend modules), so route/tool/table shape and
ARCHITECTURE.md are unchanged. DESIGN.md followed: plain labels
first ("Ratio / picture size (1920x1080)", "Roman numerals
(2026)", "Fix dull photo", "Trim plain edges"), no new visual
language.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P24 amount in words,
percent, subtitle check, pencil sketch/posterize; P23 units,
duotone/vignette, WebVTT + subtitle shift, working days,
readability; P22 colour-vision, .srt, pattern tester, photo
details, watermark; P21 photo colours, gradient, rounded/fit,
transcript tidy, contact extraction; P20 palettes/tints/shades,
sepia/invert/border, speakable, encode/hash/compare; QR maker;
money/date/text tools. Verified absent: Indian/binary/spoon units
and feet+inches height in the unit converter, a ratio/picture-size
helper, Roman numerals, and fix-dull/trim-plain-edges photo
finishing. No Roman/BMI/epoch/autocontrast tool exists anywhere in
the app (searched backend + frontend).

## Landed (all local, deterministic, stateless, no AI)

1. **Units depth + honesty** (`text_tool` action `units`):
   quintal/tola/carat/stone, cent/guntha/square-yard/square-km,
   nautical mile, knot, metric tablespoon/teaspoon (15/5 ml,
   stated), bit and binary KiB/MiB/GiB/TiB (1024-based, note
   distinguishes them from decimal KB/MB/GB). Height the way
   people say it: "5 ft 6 in to cm" = 167.64 cm. A bigha is
   refused plainly — its size changes by state, so Sangam will
   not guess it — with square feet/acres suggested instead.
   Small results print as plain decimals, not `6.2e-07`.
2. **Ratio / picture size** (`text_tool` action `ratio`):
   "1920x1080" → 16:9 + megapixels; "1920x1080 to width 1280"
   → 1280x720 keeping the shape (poster/design resize, "3:2 to
   height 800" works too); "450/600" → 3:4 = 75% (marks).
   Exact `Fraction` maths: a resize landing on half a pixel
   rounds half-up and the note says it was rounded; a repeating
   percent (1/3) shows ≈, a terminating one (1/8 = 12.5%) is
   exact and unmarked. Agent-drivable via `everyday_tool`.
3. **Roman numerals** (`text_tool` action `roman`): both ways,
   1–3999 ("2026" ↔ MMXXVI, XLIX = 49). Zero and past-3999
   refused plainly; non-standard writings (IIII, VX, IL) refused
   with the standard form named, never silently reinterpreted.
   Agent-drivable.
4. **Fix dull photo + trim plain edges** (`image_ops`):
   `fix dull photo`/`auto contrast` spreads washed-out tones
   properly dark/light (1% extreme pixels ignored so one bright
   speck cannot block it) and keeps transparency exactly, unlike
   the flatten-on-white looks. `trim plain edges`/`trim border`/
   `autocrop` cuts plain-colour or clear margins off a
   screenshot/scan to the content (small tolerance for JPEG
   fuzz); nothing plain to trim returns the picture unchanged
   and the method says so. Image-tab buttons added; `edit_photo`
   description updated (same tool, approval unchanged).

Licence/credit: no external code copied; stdlib (`fractions`,
`decimal`) + Pillow (HPND, already a dependency). Unit factors
are exact published definitions (cent = 435.6 sq ft, guntha =
1089 sq ft, tola = 11.6638038 g, metric spoons 15/5 ml).

## Evidence

- Failing-first: `tests/test_p25_creative_everyday.py` failed
  pre-fix (`quintal` unit unknown) → **5 passed** post-fix
  (isolated runner, scratch `/dev/shm/p25-creative`): Indian/
  binary/spoon units exact, decimal-vs-binary notes, height
  both spellings, bigha and cross-kind refusals; ratio picture/
  resize-exact/resize-rounded/marks/repeating-vs-terminating
  percent + refusals; Roman both ways, zero/too-large/IIII
  refusals; dull-photo spread, transparency kept, white-margin
  and clear-margin trims to exact size, nothing-to-trim honesty,
  over-wordy instruction refused; routes (ratio, roman, height
  units, unauth refused), agent enums/descriptions, UI labels.
- Neighbours: new + P24+P23+P22+P21+P20 creative +
  tool-result-schemas + frontend-perf **55 passed** (isolated
  runner) — frontend-perf green holds the first-load budget
  (additions are in lazy modules: 2 select options in life.js,
  2 buttons in image.js; no first-load growth to offset).
- Gates: node --check clean on both touched JS modules, frontend
  modules **155/155** parse+link, design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch` exit 0
  (1,327 routes / 111 modules / 182 tables / Alembic 66
  unchanged; test files 501 = +1 new), ruff on touched backend
  **201 = base** (new test file clean after import-sort fix).
- Extra edge probes (manual, same venv): 1 acre = 100 cent,
  1 GiB = 1.074 GB with binary note, tablespoon→teaspoon, knot,
  1 mm → mile as plain decimal, XLIV/MCMXCIV, VX/IL refused,
  bigha-to-acre refused, height-to-Fahrenheit refused. Probe
  caught two honesty bugs fixed before commit: half-pixel
  resize used banker's rounding (166.5 → 166, now 167) and
  terminating percents would have been labelled ≈.

## Honest leftovers

- Ambiguous units stay out rather than guessed: bigha (state-
  varying, refused with a reason), pint/fluid ounce (US vs
  imperial), month/year as time units. Imperial ton is still
  not covered (tonne/ton is metric, as before).
- Ratio resize takes width or height, not a target file size or
  print DPI; megapixels assume the x-form is pixels.
- Roman numerals are the standard 1–3999 range only (no
  vinculum/overline forms for larger numbers).
- Fix dull is one auto-contrast strength; it cannot recover
  detail a washed-out photo never recorded. Trim uses the
  top-left colour as the plain-edge colour, so a gradient or
  two-colour border is left alone (reported as nothing plain
  to trim) rather than cropped into real content.
- Live voice engines unexercised (no engine here); photo work
  is proven on synthetic images, not a real phone photo.
