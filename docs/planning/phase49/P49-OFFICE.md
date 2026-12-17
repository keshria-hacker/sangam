# P49-OFFICE-EVERYDAY — DBCS/width text family,
# eight no-AI tools

Branch `p49-office`, base `b56999b0` (Phase 48
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched, no API keys. No new route, tool, table or
Alembic revision; spreadsheet_core.js and life.js are
lazy modules, so first-load is unchanged. Central
docs not edited (coordinator consolidates); the
README/ARCHITECTURE dated Phase 48 clauses keep
their 477-functions numbers, true then.

Verified first, not repeated: SUMX*/RANDARRAY/
ARRAYTOTEXT were already built in P46-OFFICE and
HYPERLINK/ISFORMULA/FORMULATEXT/SHEET/SHEETS/AREAS
in P48-OFFICE (471 → 477). This batch takes the
next recorded `#NAME?` family from P48's leftovers:
BAHTTEXT/PHONETIC/ASC/JIS and the DBCS byte family.

## 1. Office — the DBCS/width text family

Eleven functions in both engines with identical
semantics (KNOWN_FUNCTIONS 477 → 488):

- **LEFTB/RIGHTB/MIDB/LENB/FINDB/SEARCHB/REPLACEB**
  — byte positions and lengths. The byte width is
  LibreOffice's own table, extracted whole-BMP by
  probe (LENB of every codepoint through
  LibreOffice 24.2.7.2): width 2 exactly on
  1100–11FF, 2E80–2FDF, 2FF0–31EF, 3200–4DBF,
  4E00–A4CF, AC00–D7AF, E000–FAFF, FE30–FE4F,
  FF00–FFEF; astral characters count 4; everything
  else 1 (Devanagari and ₹ count 1, half-width
  katakana counts 2 — all verified). A wide
  character only half inside a slice reads as one
  space (verified: `LEFTB("あいう",3)` is `あ `,
  `MIDB("あいう",2,2)` is two spaces,
  `REPLACEB("あいう",2,2,"X")` is ` X う`).
  FINDB/SEARCHB answer byte positions, SEARCHB
  with wildcards; a start inside the match's first
  character misses it (verified).
- **ASC/JIS** — full-width ↔ half-width. ASC
  narrows FF01–FF5E, ￥ to `\`, and full katakana
  to half (ガ → ｶﾞ, パ → ﾊﾟ, ヴ → ｳﾞ, ヷヸヹヺ →
  ﾜﾞヰﾞヱﾞｦﾞ; ヰヱヶヵ have no half form and stay —
  all verified). JIS widens ASCII (space stays,
  `\` → ￥), half katakana to full, composing
  base + ﾞ/ﾟ back (ｶﾞ → ガ, ｦﾞ → ヺ, ﾜﾞ → ヷ)
  except ウ + ﾞ, which stays ウ゛, never ヴ
  (verified).
- **PHONETIC** — Sangam stores no furigana
  reading, so the cell text itself comes back,
  which is Excel's answer for a cell with no
  stored reading; a range reads its top-left cell.
  LibreOffice reads PHONETIC `#NAME?` in every
  spelling (verified), so the ODS export note
  names it.
- **BAHTTEXT** — Thai baht words, satang rounded
  half-up on the entered decimal text (1.005 is
  101 satang, as LibreOffice answers — verified,
  never a float artefact), ลบ prefix even when
  the amount rounds to zero (-0.004, verified),
  เอ็ด only when the tens digit is present (101
  is หนึ่งร้อยหนึ่ง, 11 is สิบเอ็ด — verified),
  ล้าน repeated per six-digit group (10^12 is
  หนึ่งล้านล้าน, verified).

File spelling, verified against LibreOffice
24.2.7.2 both directions: the byte seven, ASC and
JIS are pre-2007 and ride bare in XLSX and ODS and
calculate in both; BAHTTEXT bare reads `#NAME?`
in LibreOffice, with `_xlfn.` in XLSX it
calculates there, and in ODS it rides
COM.MICROSOFT. and calculates (verified by
conversion); PHONETIC rides bare and is preserved
in both formats, reading `#NAME?` in LibreOffice.
Sangam-exported XLSX and ODS files with the family
were opened by LibreOffice headless and calculated
correctly in both formats (7/8 values each,
PHONETIC `#NAME?` as recorded). Existing defined
names with the new spellings keep their meaning
and win at call time; authoring new ones is
refused as formula words. The P48 count pin rolled
477 → 488.

Evidence: `tests/test_p49_office.py` 14 tests
(failing-first: 22 of 23 new tests failed before
across both files); neighbours isolated P48–P40
office **115 passed**; parity probe (not
committed) 60 formulas through both engines —
**0 differences**; LibreOffice round-trips above;
`node --check` clean on both touched JS files;
ruff clean on the new tests, no new errors in the
touched Python (342 pre-existing across the three
files, none in the added ranges).

## 2. Everyday — eight new no-AI tools

Verified absent first (onion, groundnut, arecanut,
cardamom, ginning, buffalo, vanilla, saffron —
zero hits in `everyday.py`, `life.js`,
`feature_tools.py`); nearest neighbours kept
distinct (cold_storage, mustard_oil, coconut_sale,
turmeric_drying, cotton_wicks, goat_milk/
milk_packets, masala_packets). All ride existing
surfaces (`POST /everyday/text`, `everyday_tool`
agent tool, lazy Calendar module), exact
Decimal/paise, plain refusals, a missing price
never fakes a margin, password maker stays out of
the agent tool. Every yield/loss/price/rate is the
user's entered number; the notes state plainly
that Sangam has no live rate and does not know the
yield. The everyday refusal message now also
names the P49 tools.

1. **Onion storage** (`onion_storage`): 50 quintal
   stored, loss 12 kg a quintal, sell ₹25/kg,
   cost ₹80,000 → 4,400 kg left, ₹110,000,
   ₹30,000 over. Loss over 100 kg a quintal
   refused plainly.
2. **Groundnut oil** (`groundnut_oil`): 20 quintal
   pods at 28 litre a quintal, sell ₹160/litre,
   cost ₹70,000 → 560 litres, ₹89,600, ₹19,600
   over.
3. **Arecanut** (`arecanut_harvest`): 200 trees at
   8 kg dry nut a tree, sell ₹450/kg, cost
   ₹500,000 → 1,600 kg, ₹720,000, ₹220,000 over.
4. **Cardamom drying** (`cardamom_drying`): 500 kg
   fresh capsules at 20 kg dry per 100 kg, sell
   ₹1,800/kg, cost ₹120,000 → 100 kg, ₹180,000,
   ₹60,000 over. Over 100 kg per 100 kg refused.
5. **Cotton ginning** (`cotton_ginning`): 100
   quintal seed cotton at 34 kg lint a quintal,
   sell ₹160/kg, cost ₹450,000 → 3,400 kg,
   ₹544,000, ₹94,000 over.
6. **Buffalo milk** (`buffalo_milk`): 10 buffaloes
   at 6 litre a buffalo a day, 30 days, sell
   ₹70/litre, cost ₹90,000 → 1,800 litres,
   ₹126,000, ₹36,000 over.
7. **Vanilla curing** (`vanilla_curing`): 200 kg
   green pods at 18 kg cured per 100 kg, sell
   ₹25,000/kg, cost ₹600,000 → 36 kg, ₹900,000,
   ₹300,000 over.
8. **Saffron** (`saffron_harvest`): 50,000 flowers
   at 6 gram per 1,000 flowers, sell ₹250/gram,
   cost ₹50,000 → 300 grams, ₹75,000, ₹25,000
   over.

Evidence: `tests/test_p49_creative_everyday.py` 9
tests (failing-first); neighbours isolated P48–P30
creative/everyday **171 passed**; extra edge probes
with exact paise (onion 33.3 quintal × loss 11.5
at ₹27.50 → ₹81,043.88; groundnut → ₹34,409.38;
cardamom → ₹115,540.18; buffalo milk →
₹86,325.75) and plain refusals (zero yield, zero
price, cost before sell never fakes a margin).
Chromium probe (Playwright, real browser, fresh
scratch DB, no provider): welcome → Begin → sign
in, command palette → Open Calendar, everyday form
ran all eight with correct results, mobile 390px
overflow 0 and buffalo-milk re-run, **13/13
checks, 0 page errors**, life.js not requested on
first load.

## Honest leftovers

- **CELL/INFO stay `#NAME?` deliberately** (P48
  record: no faked Excel platform identity).
  CUBE*/GETPIVOTDATA/RTD/WEBSERVICE/FILTERXML/
  IMAGE/TRANSLATE/DETECTLANGUAGE/STOCKHISTORY/
  FIELDVALUE/GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE
  remain service- or pivot-bound. Array constants
  (`{1,2;3,4}`) and union references still do not
  parse — parser slices of their own.
- PHONETIC cannot return a real furigana reading:
  Sangam stores none, and imported files' phonetic
  data is not carried. The text-itself answer is
  Excel's no-reading answer, not a reading.
- Byte slicing an astral character renders the
  half-included character as one space; LibreOffice
  renders its UTF-16 surrogate halves inconsistently
  (`?`/empty, verified) — LENB counts (4) agree.
  FINDB/SEARCHB of `""` answer the start position
  (Excel); LibreOffice answers `#VALUE!`
  (verified). REPLACEB past the end appends
  (Excel, and Sangam's REPLACE); LibreOffice
  errors (verified). ASC(TRUE) reads `TRUE` here;
  LibreOffice answers 1 (verified).
- Everyday tools work out only the entered figures:
  store rent/sprouting, shelling/cake value,
  harvesting/husking, picking rounds/grading,
  seed value/moisture, feed/dry days, curing
  months, corms/picking wages are outside, and no
  yield or rate is known or recommended.

## For the coordinator (RESUME Phase 49 wording)

P49-OFFICE-EVERYDAY: LEFTB/RIGHTB/MIDB/LENB/
FINDB/SEARCHB/REPLACEB/ASC/JIS (bare in XLSX/ODS),
BAHTTEXT (`_xlfn.` in XLSX, COM.MICROSOFT. in ODS)
and PHONETIC (bare, preserved; LibreOffice reads
it `#NAME?`, ODS note names it) — 11 functions,
both engines (477 → 488), LibreOffice 24.2.7.2
verified both directions and calculating
Sangam-exported files in both formats, byte-width
table extracted whole-BMP, 60-formula parity 0
diffs; CELL/INFO deliberately stay `#NAME?`.
Eight no-AI everyday tools (onion storage,
groundnut oil, arecanut, cardamom drying, cotton
ginning, buffalo milk, vanilla curing, saffron)
on existing surfaces, exact paise. Counts stay
729/4/0. Evidence: 14 + 9 new tests; neighbours
isolated 115 office, 171 creative/everyday;
Chromium 13/13. Commits office `272f1986`,
everyday `e4b739e7`, docs on `p49-office` from
`b56999b0`; not merged, coordinator merges.
