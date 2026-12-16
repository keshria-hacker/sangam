# P38-OFFICE — A-variants, MIRR/EFFECT/NOMINAL, DAYS360, omitted arguments

Branch `p38-office`, base `b960da7f` (Phase 37 COMPLETE).
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and
the language hold untouched. No UI change (the grid
already shows computed values; the new functions and the
omitted-argument grammar simply calculate); Phase 23 UI
laws and DESIGN.md untouched.

## Audit

Phase 37 recorded its own leftovers honestly: the
A-variants (`AVERAGEA`, `STDEVA` — text/boolean counting
differs from Sangam's aggregate reading), financial
leftovers (`MIRR`/`EFFECT`), `DAYS360`, and omitted
middle arguments generally (`TEXTSPLIT(text,,";")`)
still read `#NAME?` / did not parse. This batch closes
that recorded list in both engines with identical
semantics. Nothing verified in Phase 37 was repeated;
the P37 record was the spec. One more genuine depth
item was hunted and closed with it: `NOMINAL`, EFFECT's
inverse, was missing beside it.

## What landed

### 1. The A-variants — AVERAGEA, MAXA, MINA, STDEVA, STDEVPA, VARA, VARPA

One shared reading (`_a_number` / `aNumber`), verified
against LibreOffice 24.2.7.2: text — numeric text
included — counts 0, TRUE 1, FALSE 0, a date its Excel
serial, `""` 0; only a truly empty cell is skipped.
So `AVERAGEA` over 10 / "apple" / TRUE / FALSE / empty /
"05" (text) / 20 is 31/6, where Sangam's ordinary
aggregate reading (numeric text counts, booleans skip)
would answer differently — the two readings now coexist
exactly as in Excel. Sample forms need two values
(`#DIV/0!`), population forms one; `AVERAGEA` over only
empty cells is `#DIV/0!`, `MAXA`/`MINA` read 0.

### 2. MIRR, EFFECT, NOMINAL

`MIRR(values, finance, reinvest)`: positives compound
forward at the reinvest rate, negatives discount back at
the finance rate, over n−1 periods. No positive or no
negative flow is `#DIV/0!` (Excel; LibreOffice Err:502),
a rate at or below −100% is `#NUM!`. Cash-flow positions
follow Sangam's existing IRR/NPV reading (non-numeric
cells do not take a period). `EFFECT`/`NOMINAL` truncate
periods (verified), a negative rate or fewer than one
period is `#NUM!`, a zero EFFECT rate is honestly 0
(LibreOffice-verified), `NOMINAL(0,…)` is `#NUM!`.

### 3. DAYS360, both methods

US/NASD by default, European with TRUE — every expected
value read back from LibreOffice 24.2.7.2, including the
edges: a start on February's last day or the 31st counts
as the 30th, an end on the 31st counts as the 30th only
when the adjusted start is the 30th or later (so
28 Feb → 31 Mar is 30 here even though YEARFRAC basis 0
counts 31 — its own quirk, kept there), European caps
both days at 30, reversed dates answer negative with no
swapping, and a February-last same day reads −2 US /
0 European exactly as LibreOffice answers.

### 4. Omitted arguments generally

The grammar now parses `F(1,,3)`, `F(1,)` and `F(,3)` in
both engines: an omitted slot is a `missing` node counted
in the arity (`IF(TRUE,1,,)` is still too many
arguments), and its value reads 0 as a number, FALSE as
a boolean and "" as text, and aggregates count it —
`AVERAGE(1,,3)` is 4/3, `COUNT(1,,3)` is 3,
`AND(TRUE,,TRUE)` is FALSE, `LEFT("abc",)` is "",
`TEXTSPLIT("a;b",, ";")` splits by rows, a cell
returning an omitted argument shows 0 (all
LibreOffice-verified where LibreOffice can calculate).
An omitted argument in a LAMBDA call (`f(1,,3)`) leaves
that parameter omitted: `ISOMITTED` reads it, any other
use is `#VALUE!`, exactly as for a trailing optional
parameter left out. It is distinct from an empty cell
(aggregates skip those) and from `_OMITTED`.

Existing defined names / LET variables with the new
spellings (`Mirr` the LAMBDA) keep their meaning and win
at call time; authoring new ones is refused as formula
words, as with P36/P37.

## Evidence

- Focused: `tests/test_p38_office.py` (12 tests) —
  **12 passed** isolated (`/dev/shm/s38off`).
- Neighbours: P37–P30 office + P10 sheet **124 passed**
  with P38, P29–P11 office **191 passed** isolated.
  Total office evidence **315 passed, 0 failed**.
- Parity probe (not committed): 54 formulas through the
  Python and JS engines — **0 differences** beyond
  int/float spelling, including error codes, dates and
  the omitted-argument shapes.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (14 formulas — the
  A-variants, MIRR/EFFECT/NOMINAL, DAYS360 both methods,
  omitted arguments as `,,` / `;;`) → LibreOffice
  calculates every one to the same value; its XLSX→ODS
  and ODS→XLSX conversions re-import into Sangam with
  every formula intact (omitted slots preserved) and
  correct. LibreOffice-produced probe files (53 + 33
  formulas) import and calculate in Sangam. All eleven
  new functions are old enough to ride bare in XLSX/ODS
  — no `_xlfn.` / `COM.MICROSOFT.` spelling (verified
  bare calculates there).
- `git diff --check` clean; ruff on touched Python:
  1 pre-existing error (PLR0917 on `sort_range`,
  present on base), none new; new test file clean;
  `node --check` clean on the JS mirror.

## Honest leftovers

- `TEXTSPLIT` with an omitted delimiter calculates in
  Sangam and Excel; LibreOffice 24.2 still cannot
  calculate TEXTSPLIT at all (`#NAME?`, as in P37) — the
  formula is preserved and the ODS export note already
  names it. `_xlfn.` spelling still not verified against
  real Excel, as before.
- MIRR cash-flow positions follow the existing IRR/NPV
  reading: a text/empty cell inside the values range
  does not take a period. Excel treats an empty cell in
  a MIRR range as a zero flow in its period; matching
  that exactly would also change IRR/NPV, so it is
  recorded here rather than changed silently in one
  function.
- EFFECT(0, n) answers 0 (LibreOffice-verified);
  Microsoft's documentation can be read as `#NUM!` for
  a zero nominal rate, unverified against real Excel.
- Still `#NAME?`, not in this slice: the remaining
  classic financial/statistical tail (e.g. `DOLLARDE`,
  `TBILLPRICE`, `FVSCHEDULE`, `SKEW`/`KURT` if absent)
  was not audited exhaustively; the recorded P37 list
  is closed, a fresh audit would name the next slice.

## For the coordinator (RESUME Phase 38 wording)

P38-OFFICE: the Phase 37 recorded spreadsheet leftovers
close — the A-variants (AVERAGEA/MAXA/MINA/STDEVA/
STDEVPA/VARA/VARPA, text/booleans counting), MIRR and
EFFECT (plus NOMINAL, its inverse, hunted as one more
genuine gap), DAYS360 US/European, and omitted middle
arguments generally (`TEXTSPLIT(text,,";")`, `SUM(1,,2)`,
omitted LAMBDA arguments reading ISOMITTED) — both
engines, identical semantics. XLSX/ODS bare spellings
and `,,`/`;;` omitted slots verified against LibreOffice
24.2.7.2 both ways. Counts stay 729/4/0. Evidence: 315
office tests passed incl. 12 new, 54-formula Py↔JS
parity 0 diffs, LibreOffice round-trips both directions.
