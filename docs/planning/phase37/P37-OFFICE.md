# P37-OFFICE — dotted spellings, YEARFRAC, TEXTSPLIT, REGEX*, RAND

Branch `p37-office`, base `4ca884ad` (Phase 36 COMPLETE),
code commit `96bd5514`.
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and
the language hold untouched. No UI change (the grid
already shows computed values and spills; the new
functions simply calculate); Phase 23 UI laws and
DESIGN.md untouched.

## Audit

Phase 36 recorded its own leftovers honestly: dotted
modern spellings (`STDEV.S` etc.), `YEARFRAC`,
`NETWORKDAYS.INTL`/`WORKDAY.INTL`, `TEXTSPLIT`, `REGEX*`
and `RAND` (volatile) still read `#NAME?`. This batch
closes that recorded list — 26 functions — in both
engines with identical semantics. Nothing verified in
Phase 36 was repeated; the P36 record was the spec.

## What landed

### 1. Dotted spellings and the .INTL pair

- Exact aliases of the P36 classics: `STDEV.S`,
  `STDEV.P`, `VAR.S`, `VAR.P`, `MODE.SNGL`, `RANK.EQ`,
  `PERCENTILE.INC`, `QUARTILE.INC`.
- New semantics: `MODE.MULT` (spills down, first-seen
  order, `#N/A` with no repeat), `RANK.AVG` (ties share
  the average rank), `PERCENTILE.EXC` / `QUARTILE.EXC`
  (exclusive rank `k*(n+1)`; outside the data is
  `#NUM!`, never clamped), `CEILING.MATH` / `FLOOR.MATH`
  (toward +∞/−∞, significance sign ignored, nonzero
  mode flips negatives), `CEILING.PRECISE` /
  `FLOOR.PRECISE` / `ISO.CEILING`.
- `NETWORKDAYS.INTL` / `WORKDAY.INTL`: weekend as Excel
  code (1–7, 11–17) or a seven-character Monday-first
  0/1 string, holidays, reversed ranges negative,
  all-weekend `WORKDAY.INTL` refuses `#VALUE!`.

### 2. YEARFRAC, all five bases

US 30/360 with Excel's February quirk kept faithfully
(start on February's last day counts as the 30th after
the 31st check, so 28 Feb → 31 Mar counts 31; both
February-last counts a whole year), actual/actual with
Excel's rule (366 within a leap span, average year
length for longer spans — not ISDA), actual/360,
actual/365, European 30/360. Date order does not
matter; basis outside 0–4 is `#NUM!`. Every expected
value in the tests was read back from a real
LibreOffice 24.2.7.2 conversion.

### 3. TEXTSPLIT

Column/row/both delimiters spilling right/down/grid,
several delimiters from a range, `ignore_empty`,
case-insensitive `match_mode`, ragged rows padded
`#N/A` or a named pad, empty array `#CALC!`. An
empty-string delimiter means no split on that axis
(how a row-only split is written here, since omitted
middle arguments are not in Sangam's grammar).

### 4. REGEXTEST / REGEXEXTRACT / REGEXREPLACE — bounded

A user's pattern is untrusted input, so neither engine
uses its native backtracking regex (Python `re`, JS
`RegExp`) — one cell could hang the grid (ReDoS).
Both engines run a small Pike-VM written for this
batch, mirrored line for line: every thread steps
together, cost is O(text × program), with caps
(pattern 1,000 chars, text 32,767, program 4,000
instructions, 3M step budget) past which the cell
reads `#VALUE!`. Catastrophic shapes —
`(a+)+$`, `(a|aa)+$` over 2,000 a's — answer at once
(test-pinned). Supported: literals, `.`, classes,
`^ $ \b \B \A \z`, `\d\D\w\W\s\S` (ASCII), capturing
and non-capturing groups, alternation, greedy/lazy
quantifiers incl. `{m,n}`, `\n\r\t\f\v\0\xHH\uHHHH`,
escaped punctuation, leading `(?i)`/`(?s)`.
Backreferences, lookaround, named/atomic/possessive
groups and `\p{...}` refuse `#VALUE!` rather than
guessing. `REGEXEXTRACT` modes 0/1/2 (first / all
spilling across the row / capture groups across the
row), `REGEXREPLACE` occurrence and `$1`/`$&`/`$$`/
`` $` ``/`$'` replacement, Excel's case_sensitivity
argument (0 sensitive, 1 ignores case).

### 5. RAND / RANDBETWEEN — volatile, honestly

A fresh draw on every recalculation (every Python
evaluate pass, every grid recompute), never a faked
fixed value. Within one pass a cell's value is cached
like any other, so two cells reading one RAND cell
agree, as in Excel; `=RAND()=RAND()` in one formula
draws twice, also as in Excel. `RANDBETWEEN` truncates
bounds, `low > high` is `#NUM!`, absurd spans refuse
`#VALUE!` identically in both engines.

### 6. File spelling, verified against LibreOffice

- XLSX: the dotted family, `.INTL`, `TEXTSPLIT` and
  `REGEX*` ride `_xlfn.` (bare they read `#NAME?` in
  LibreOffice, verified); `YEARFRAC`/`RAND`/
  `RANDBETWEEN` ride bare. LibreOffice calculates the
  dotted family and YEARFRAC from Sangam's XLSX;
  `.INTL`/`TEXTSPLIT`/`REGEX*`/`ISO.CEILING` are
  preserved and re-import into Sangam intact.
- ODS: the dotted family, `.INTL` pair and
  `ISO.CEILING` ride `COM.MICROSOFT.*` and LibreOffice
  **calculates** them from Sangam's ODS (verified —
  bare or `_xlfn.` they read `#NAME?` there).
  `TEXTSPLIT`/`REGEX*` ride `_xlfn.` preserved and are
  named in the ODS export note. Bare `REGEXTEST` in
  ODS was deliberately not used: LibreOffice
  calculates it with different meaning (it answers a
  position, 3, not TRUE — verified sibling trap).
- Import: LibreOffice-produced XLSX and ODS carrying
  all 39 probe formulas (including the ones LibreOffice
  itself cannot calculate) import into Sangam and every
  one calculates correctly.
- Excel wins on error codes where LibreOffice differs:
  `PERCENTILE.EXC`/`QUARTILE.EXC` outside the data and
  `YEARFRAC` basis 5 are `#NUM!` (LibreOffice
  `#VALUE!`), `MODE.MULT` no-repeat is `#N/A`
  (LibreOffice `#VALUE!`).
- Existing defined names / LET variables with these
  spellings (`Rand` the LAMBDA) keep their meaning and
  win at call time; authoring new ones is refused as
  formula words, as with P36.

## Evidence

- Focused: `tests/test_p37_office.py` (15 tests) —
  **15 passed** isolated (`/dev/shm/p37off`).
- Neighbours: P36–P30 office + P10 sheet **97 passed**
  with P37 (112 total), P29–P11 office **191 passed**
  isolated. Total office evidence **303 passed,
  0 failed**.
- Parity probe (not committed): 104 formulas through
  the Python and JS engines — **0 differences**,
  including error codes, dates, spill reads and the
  ReDoS shapes (RAND values excluded by design; its
  deterministic edges are in the probe).
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX/ODS (20 formulas) →
  LibreOffice calculates the dotted family, YEARFRAC,
  RAND/RANDBETWEEN (XLSX) and additionally `.INTL` /
  `ISO.CEILING` (ODS `COM.MICROSOFT.*`), preserves
  `TEXTSPLIT`/`REGEX*` → its conversions re-import
  into Sangam with every formula intact and correct.
  LibreOffice-produced probe files (39 formulas)
  import and calculate fully in Sangam.
- `git diff --check` clean; ruff on touched Python:
  1 pre-existing error (PLR0917 on `sort_range`,
  present on base), none new; new test file clean.

## Honest leftovers

- LibreOffice cannot calculate `TEXTSPLIT` /
  `REGEXEXTRACT` / `REGEXREPLACE` yet, nor `.INTL` /
  `ISO.CEILING` from XLSX (verified); Excel and Sangam
  can, formulas are preserved, and the ODS export note
  names TEXTSPLIT/REGEX. `_xlfn.` spelling still not
  verified against real Excel — only LibreOffice
  preservation and Sangam's own reader, as before.
- REGEX subset is bounded by design: no
  backreferences, lookaround, named groups or
  `\p{...}` (refused `#VALUE!`); `\d\w\s` are ASCII;
  `$` is end-of-text only. Capture semantics are
  leftmost-first (Pike VM), which can differ from
  .NET in pathological capture cases.
- Still `#NAME?`, not in this slice: the A-variants
  (`AVERAGEA`, `STDEVA` — text/boolean counting differs
  from Sangam's aggregate reading), financial leftovers
  (`MIRR`/`EFFECT`), `DAYS360`, and omitted middle
  arguments generally (`TEXTSPLIT(text,,";")`).
- RAND redraws on every grid recompute, including
  edits elsewhere — that is Excel's volatile behaviour,
  kept honest rather than frozen.

## For the coordinator (RESUME Phase 37 wording)

P37-OFFICE: the Phase 36 recorded spreadsheet leftovers
close — dotted spellings (STDEV.S/P, VAR.S/P,
MODE.SNGL/MULT, RANK.EQ/AVG, PERCENTILE/QUARTILE
.INC/.EXC, CEILING/FLOOR.MATH/PRECISE, ISO.CEILING,
NETWORKDAYS/WORKDAY.INTL), YEARFRAC all bases,
TEXTSPLIT with spill, REGEXTEST/EXTRACT/REPLACE on a
bounded Pike-VM engine in both languages (user regex
can never hang the grid), RAND/RANDBETWEEN honestly
volatile (fresh per recalculation, stable within one
pass). XLSX `_xlfn.` / ODS `COM.MICROSOFT.` spellings
verified against LibreOffice 24.2.7.2 both ways;
TEXTSPLIT/REGEX named in the ODS export note. Counts
stay 729/4/0. Evidence: 303 office tests passed incl.
15 new, 104-formula Py↔JS parity 0 diffs, LibreOffice
round-trips both directions.
