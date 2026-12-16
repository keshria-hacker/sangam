# P39-OFFICE — classic financial/statistical tail, IPMT type-1 fix

Branch `p39-office`, base `19decf52` (Phase 38 COMPLETE).
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676) are
untouched. No push, no packaging, flagged decisions and
the language hold untouched. No UI change (the grid
already shows computed values; the new functions simply
calculate); Phase 23 UI laws and DESIGN.md untouched.
RESUME/CODEX_PROGRESS/CHANGELOG/ARCHITECTURE not edited
(coordinator consolidates).

## Audit

Phase 38 closed its recorded list and left one honest
leftover: "the remaining classic financial/statistical
tail (e.g. `DOLLARDE`, `TBILLPRICE`, `FVSCHEDULE`,
`SKEW`/`KURT` if absent) was not audited exhaustively; a
fresh audit would name the next slice." This batch is
that audit's slice — 25 functions, all verified absent
from `KNOWN_FUNCTIONS` on the base — in both engines
with identical semantics. Nothing verified in Phase
37/38 was repeated. Verifying CUMIPMT also exposed a
genuine pre-existing defect, fixed with it (below).

## What landed

### 1. Shape/spread statistics

`SKEW`, `SKEW.P`, `KURT`, `AVEDEV`, `DEVSQ`, `TRIMMEAN`,
`PERCENTRANK` / `PERCENTRANK.INC` / `PERCENTRANK.EXC`.
Values read back from LibreOffice 24.2.7.2. TRIMMEAN's
excluded count is percent×n rounded down to an even
number; PERCENTRANK interpolates between values (a
repeat ranks at its first occurrence), rounds to the
significance digits (3 by default), `.INC` spans 0..1
over n−1 and `.EXC` 1/(n+1)..n/(n+1). Too few values or
no spread is `#DIV/0!`, AVEDEV of nothing `#NUM!`,
PERCENTRANK outside the data `#N/A`, bad TRIMMEAN
percent / significance `#NUM!` (Excel codes;
LibreOffice spells several of these `#VALUE!`).

### 2. The classic financial tail

`DOLLARDE`/`DOLLARFR` (Excel's ceil(log10(fraction))
digits; zero fraction `#DIV/0!`, negative `#NUM!`),
`FVSCHEDULE`, `CUMIPMT`/`CUMPRINC` (closed form over
the IPMT identity, so a huge span never loops),
`ISPMT`, `PDURATION`, `RRI`, `DB` (rate rounded to
three decimals, first period prorated by month, a short
first year leaves a life+1th period), `VDB` (declining
at factor/life, switching to straight-line when larger
unless no_switch, never below salvage, fractional
start/end prorate their period), `DISC`/`INTRATE`/
`RECEIVED` (all five bases; basis 1 counts actual days
over the settlement year's length — verified across
year ends, where it differs from YEARFRAC basis 1),
and `TBILLEQ`/`TBILLPRICE`/`TBILLYIELD`. Bad shapes
are `#NUM!` (Excel; LibreOffice `#VALUE!`).

### 3. IPMT/PPMT type-1 first period (defect fix)

A type-1 first payment falls at the start of the first
period and carries no interest; Sangam charged
pv·rate/(1+rate) there (periods ≥ 2 were correct).
Found because CUMIPMT type 1 disagreed with
LibreOffice by exactly that amount. Fixed in both
engines and test-pinned; no existing test pinned the
wrong value.

### 4. File spelling, verified against LibreOffice

- XLSX: `SKEW.P`, `PERCENTRANK.INC/.EXC`, `PDURATION`,
  `RRI` ride `_xlfn.` (bare they read `#NAME?` in
  LibreOffice, verified); the other 21 ride bare.
- ODS: `PERCENTRANK.INC/.EXC` ride `COM.MICROSOFT.*`,
  `SKEW.P` its native `SKEWP` spelling (export writes
  it, import maps it back — `document.py`), and
  `PDURATION`/`RRI` plus the classic tail ride bare.
  LibreOffice calculates all of them there (verified).
- Existing defined names / LET variables with the new
  spellings (`Skew`, `Disc` the LAMBDAs) keep their
  meaning and win at call time; authoring new ones is
  refused as formula words, as with P36–P38.

## Evidence

- Focused: `tests/test_p39_office.py` (15 tests).
- Neighbours isolated (`/dev/shm/s39off`, `s39off2`):
  P39–P30 office **122 passed**, P29–P11 office + P10
  sheet **208 passed**. Total office evidence **330
  passed, 0 failed**.
- Parity probe (not committed): 58 formulas through
  the Python and JS engines — **0 differences**,
  including error codes and the IPMT fix.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (14 formulas across
  the family) → LibreOffice calculates every one to
  the same value from both formats; its XLSX and ODS
  conversions re-import into Sangam with every formula
  intact (`_xlfn.`/`COM.MICROSOFT.`/`SKEWP` spellings
  read back) and correct. Probe files (100+ formulas)
  read back from LibreOffice supplied the expected
  values and error-code differences.
- `git diff --check` clean; ruff on touched Python:
  1 pre-existing error (PLR0917 on `sort_range`,
  present on base, as in P38), none new; new test
  file clean; `node --check` clean on the JS mirror.

## Honest leftovers

- TBILL* day counts: Excel counts actual days to
  maturity and Sangam does too; LibreOffice counts
  DAYS360+1 there (verified across spans, e.g.
  15 Jan → 15 Dec 2024 is 335 actual / 331 there, so
  TBILLPRICE reads 91.625 here and 91.725 there).
  Excel wins, recorded rather than matched.
- LibreOffice's INTRATE/RECEIVED count some February
  spans a day differently from its own DISC (verified:
  15 Feb → 15 May 2024 basis 0 is 89 there, 90 for
  DISC/YEARFRAC). Sangam keeps the one documented
  B/DSM count for all three, as DISC there does.
- TRIMMEAN percent = 1 is refused `#NUM!` (LibreOffice
  refuses it too, as `#VALUE!`); Microsoft's docs can
  be read as allowing percent up to 1, unverified
  against real Excel. `_xlfn.` spelling likewise
  still not verified against real Excel, as before.
- Still `#NAME?`, not in this slice: the bond-coupon
  family (PRICE/YIELD/ACCRINT/COUP*/DURATION/
  MDURATION/ODD*), distribution functions
  (NORM.*/T.DIST/…), regression (SLOPE/INTERCEPT/
  CORREL/FORECAST/TREND/LINEST) and the remaining
  math/text tail (SINH family, ROMAN/ARABIC, BASE/
  DECIMAL, BIT*) were audited as absent but not built;
  they name the next slices. MIRR's empty-cell period
  reading stays as recorded in P38.

## For the coordinator (RESUME Phase 39 wording)

P39-OFFICE: the P38-recorded classic
financial/statistical tail closes — SKEW/SKEW.P/KURT/
AVEDEV/DEVSQ/TRIMMEAN/PERCENTRANK(.INC/.EXC),
DOLLARDE/DOLLARFR, FVSCHEDULE, CUMIPMT/CUMPRINC,
ISPMT, PDURATION, RRI, DB, VDB, DISC/INTRATE/RECEIVED
(all bases), TBILLEQ/TBILLPRICE/TBILLYIELD — both
engines, identical semantics, plus an IPMT/PPMT type-1
first-period interest defect found and fixed while
verifying CUMIPMT. XLSX `_xlfn.` / ODS
`COM.MICROSOFT.` + native `SKEWP` spellings verified
against LibreOffice 24.2.7.2 both ways; TBILL actual-day
count and DISC-family February count follow Excel
where LibreOffice deviates (recorded). Counts stay
729/4/0. Evidence: 330 office tests passed incl. 15
new, 58-formula Py↔JS parity 0 diffs, LibreOffice
round-trips both directions.
