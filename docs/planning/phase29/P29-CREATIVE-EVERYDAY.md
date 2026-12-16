# P29-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `p29-creative`, base `c4fb1830` (Phase 28 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning and
FaceSwap explicitly not built; local only, no push/packaging/
white-box/black-box, coordinator merges. No new route, tool,
table or Alembic revision: everything rides existing surfaces
(`POST /everyday/text`, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules),
so route/tool/table shape and ARCHITECTURE.md are unchanged
(test files 525 → 526). DESIGN.md followed: plain labels first
("Print size (3000x2000 pixels at 300 dpi)", "Curtain fabric",
"Mirror art"), no new visual language.

## Audit (probed in code before claiming a gap)

Already present, therefore NOT rebuilt: everything in the P28
record (recipe scaling, paint/tiles, travel, pay, tip/split,
subtitle convert, passport size) and earlier (exact-paise money,
fuel/electricity/marks, scan look, SIP/clock/fractions, units/
ratio/Roman, amount in words/percent, colour vision/.srt/
pattern tester, palettes/gradient, QR, money/date tools incl.
days-between/age, focus timer, flip/rotate/crop-aspect photo
ops, agent-vision grid overlay). Verified absent (searched
backend + frontend): print size/DPI maths, curtain fabric,
knitting/crochet gauge, garden bed spacing/soil, music tempo,
water-tank litres, mirror-half photo art. BMI/shoe-size style
tables were deliberately not chosen (health/brand-varying
tables would need guessing).

## Landed (all local, deterministic, stateless, no AI)

1. **Print size** (`text_tool` action `print_size`):
   "3000x2000 pixels at 300 dpi" → 10 x 6.67 inch (25.4 x
   16.93 cm); "6x4 inch at 300 dpi" → 1,800 x 1,200 pixels;
   "15x10 cm at 300 dpi" → 1,772 x 1,181; "a4 at 300 dpi" →
   210 x 297 mm, 2,480 x 3,508 pixels (A3/A5/A6 likewise).
   Exact Decimal (1 inch = 2.54 cm), pixels rounded half-up
   and named as rounded; printer margins/bleed excluded in
   the note, DPI-on-screen honesty stated.
2. **Curtain fabric** (`fabric`): "window 6 ft wide, 7 ft
   drop, fabric 54 inch wide, fullness 2, hem 6 inch" → 3
   panels, 6.86 m total. Panels rounded up; fullness
   defaults to 2 and is named as assumed; no hem added
   unless entered. Pattern-repeat matching, shrinkage and
   seam allowances excluded in the note (a pattern-repeat
   input is refused, not silently ignored).
3. **Knitting gauge** (`knitting`): "20 stitches and 28
   rows per 10 cm, want 50 cm wide and 60 cm long" → 100
   stitches, 168 rows; per-4-inch gauges and mixed units
   converted exactly. Counts rounded to whole stitches with
   the exact figure shown (94.5 → 95, named); pattern
   repeats/edge stitches excluded in the note; a rows gauge
   without a wanted length (or the reverse) is refused
   rather than half-used.
4. **Garden bed** (`garden`): "bed 10 ft x 4 ft, spacing
   12 inch" → 10 x 4 = 40 plants (square grid, first plants
   half a spacing from the edge); ", soil depth 6 inch" →
   566.34 litres (20 cubic feet). Metric beds/spacing exact
   in cm. Spacing bigger than the bed refused plainly; soil
   settling named in the note.
5. **Music tempo** (`tempo`): "120 bpm, 32 bars, 4 beats
   per bar" → 128 beats, 1 minute 4 seconds, 500 ms a beat
   (eighth 250 ms, sixteenth 125 ms for delay settings);
   "120 bpm" alone gives beat times; "420 beats in 3
   minutes 30 seconds" → 120 bpm. Exact `Fraction` maths;
   steady-tempo assumption named.
6. **Water tank** (`tank`): "tank 4 ft x 3 ft x 3 ft" →
   1,019.41 litres; "round tank diameter 4 ft, height 3 ft"
   → about 1,067.52 litres (pi, marked "about"); optional
   ", fills at 20 litres per minute" → 50.97 minutes from
   empty. Exact cm maths; note says enter inside
   measurements — walls/lid/outlet make usable water less.
7. **Mirror art photo** (`image_ops`): "mirror art" /
   "mirror left half" / "mirror right half" mirrors one
   half onto the other (symmetry art for faces/buildings/
   patterns). Size and transparency kept exactly, odd width
   keeps its centre column, no face detection claimed;
   over-wordy instructions refused. Image-tab "Mirror art"
   button; `edit_photo` description updated (same tool,
   approval unchanged).

Licence/credit: no external code copied; stdlib (`decimal`,
`fractions`) + Pillow (HPND, already a dependency). A-series
paper sizes are the ISO 216 dimensions.

## Evidence

- Failing-first: `tests/test_p29_creative_everyday.py` **8
  failed** pre-fix → **8 passed** post-fix (isolated runner,
  scratch `/dev/shm/s29cre`): print pixels/inch/cm/A4 +
  refusals; curtain panels/fullness-assumed/hem honesty +
  refusals; gauge stitches/rows/per-4-inch/rounding named +
  refusals; garden grid/soil/metric + refusals; tempo bars/
  beat-ms/reverse + refusals; tank box/round/fill/metric +
  refusals; mirror left/right/odd-width centre column,
  over-wordy refused; routes (all six actions, unauth
  refused), agent enums/descriptions, UI labels. One test
  expectation was corrected during the run (right-half
  mirror order — the code's symmetry was right).
- Neighbours: new + P28–P20 creative + P19/P18 everyday
  **73 passed** (isolated runner). Additions are in lazy
  modules (6 select options in life.js, 1 button + 1 bind in
  image.js), so first-load does not grow.
- Gates: node --check clean on both touched JS modules,
  frontend modules **155/155** parse+link
  (`node --experimental-vm-modules`), design-slop **0 FAIL /
  1 deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (111 route modules / 182 tables unchanged; test
  files 526 = +1 new), ruff on touched backend + new test
  **198 = base 198** (new test file clean after one import-
  order fix).
- Extra edge probes (manual, same venv): 90 bpm 16 bars of
  3 → 32 seconds, 666.67 ms beat; A3 at 150 dpi; curtain
  fullness 1.5 with 44-inch fabric → 5 panels; gauge for
  1 m wide; metric bed soil 800 litres; round metric tank
  about 785.4 litres; 0 bars / hem-before-fullness /
  trailing-words refusals all plain.

## Honest leftovers

- Print size is arithmetic only: printer margins, bleed,
  paper actually loaded and colour quality are not checked.
- Curtain fabric is panels × length: pattern-repeat
  matching, shrinkage, seam allowances, heading tape and
  lining are not modelled (note says buy a little extra).
- Knitting counts come from the entered swatch: yarn,
  needle size, blocking change and pattern repeats stay
  the maker's judgement.
- Garden is a square grid: staggered rows, paths, bed
  edges, plant spread and soil type/compaction are not
  modelled.
- Tempo assumes a steady beat: rubato, tempo changes and
  pick-up bars are not covered.
- Tank litres assume the entered inside size filled to the
  top: usable water is less (note says so); no weight/load
  check for where the tank sits.
- Mirror art is a fixed centre split: the person chooses
  the crop first if the subject is off-centre; proven on
  synthetic images, not a real phone photo.
