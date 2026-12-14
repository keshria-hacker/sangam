# P18-EVERYDAY — everyday tools depth, no-AI first (2026-12-14)

Branch `phase18/everyday`, base `a9fcd035`. Counts 729/4/0 unchanged;
language held; flagged (voice cloning/FaceSwap/analytics/OS tweaking)
untouched; local only, no push, coordinator merges.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: calculator + narrow unit
converter (length/mass/volume/time/temperature, `life_routes`), money
in/out records, and the whole P17 set (PDF merge/split/rotate/shrink,
JSON/CSV/XML tidy+check, password maker, QR, split-a-bill, habits,
focus timer). Single-image instruction editing exists in the Image
tab (resize/convert by instruction) but has no shrink-to-a-size-limit
path and is not where a form-upload job lives. Colour contrast existed
only inside theme settings. Verified absent: loan/EMI and GST/
discount money maths, date/age maths, plain text tools, a standalone
colour checker, photo shrink-to-KB with metadata stripping, wider
units (area/speed/data/cooking), currency conversion.

## Landed (all stateless, Calendar page "Everyday tools")

1. **Loan & money maths** (`POST /everyday/money`): EMI with total
   interest and year-by-year still-owed, savings interest (yearly
   compounding, simple shown for comparison), GST add/remove,
   discount, and currency **only at a rate the user enters** — Sangam
   has no live rate feed and says so instead of inventing one.
2. **Dates & age** (`POST /everyday/dates`): days/weeks between,
   Monday–Friday working days (holidays honestly not known), age in
   years/months/days, add days/weeks/months/years with month-end
   clamping (31 Jan + 1 month = 28 Feb).
3. **Text tools** (`POST /everyday/text`): word/character/sentence
   count + reading time, case change, tidy lines (sort/remove
   repeats/blank/reverse), link name (slug, accents folded), CSV/TSV
   → markdown table with pipes escaped and ragged rows refused.
4. **Colour checker** (`POST /everyday/colour`): hex/rgb/hsl in, all
   three out, WCAG contrast ratio against a background with AA
   (4.5:1) and large-text (3:1) verdicts in plain words.
5. **Photo shrinker** (`POST /everyday/image`, Pillow already a
   dependency): resize to max width, convert JPG/PNG/WebP, shrink
   under a KB target (quality first, then dimensions; if the target
   cannot be met the smallest honest result is returned and flagged
   in `X-Sangam-Under-Target`, never faked). EXIF orientation applied,
   then all metadata — including location — dropped by re-encoding.
   Caps: 25 MB, 40 megapixels.
6. **Wider units** (`life_data.convert_unit`): area (sqm/sqft/sqkm/
   acre/hectare), speed (kmh/mph/ms/knot), data (KB/MB/GB decimal
   kept apart from KiB/MiB/GiB binary), cooking (tsp/tbsp/cup/floz),
   tonne/quintal/mg, plus aliases (`km/h`, `sq ft`, `litre`).

Agent: `everyday_tool` gains read-only `money`/`dates`/`text`/
`colour` actions (same tool, still 65 tools, allow-tier, nothing
stored, no approval/undo needed because nothing changes). Password
and photo stay refused in chat — a password must not land in a
transcript and a photo is a file the user handles in the panel.
Decision recorded here per delegation.

Shape: routes 1,317 → 1,322 (+5, §13.2 rows added), route modules
111 unchanged, tables 182 unchanged, Alembic 64 unchanged, frontend
JS 155 unchanged (lazy calendar module, first-load untouched),
test files 456.

## Evidence

- Failing-first: `tests/test_p18_everyday.py` failed on the first
  test (404 on `/api/everyday/money`) → 8 passed (EMI exact + zero-
  rate, GST round-trip, discount, compound interest, currency note,
  working days, age boundary, month-end clamp, text count/case/
  lines/slug/table + ragged refusal, colour/contrast 21:1, photo
  resize/convert/EXIF-strip/under-20KB/impossible-target honesty,
  wider units, agent actions + password/photo refusal, UI labels,
  auth refusal).
- Neighbours: P17 capability + P8 life + tool result schemas
  20 passed; docs-routes drift pin re-based 1,317 → 1,322 with
  reason, drift + new tests 10 passed together; frontend
  155/155 parse+link; design-slop 0 FAIL / 1 WARN (deliberate);
  ruff new tests clean, backend remaining findings are the house
  complexity/local-Pillow-import classes already in neighbours.

## Honest leftovers

- Currency is only as good as the rate entered; no live feed by
  design (offline-honest).
- Working days know weekends only, not public holidays.
- Photo shrink floor: quality 30 / ~32px; a tiny target on a busy
  photo returns the smallest honest file, flagged not-under-target.
- Loan maths is fixed-rate, no fees/floating rate/part-payments.
- No saved history for any of these — stateless by design.
