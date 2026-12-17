# P45-OFFICE — engineering conversion functions

Branch `p45-office`, base `3a724e71` (Phase 44
COMPLETE). Counts stay **729 Implemented / 4
Partially / 0 Not implemented**; the 4 Partials
(SG-0095/0184/0189/0676) are untouched. No push, no
packaging, flagged decisions and the language hold
untouched. No UI surface change (the grid already
shows computed values; the new functions simply
calculate); DESIGN.md untouched. RESUME head not
edited (coordinator consolidates); ARCHITECTURE.md
unchanged (no route/table/shape change).

## Audit

P44-OFFICE recorded the remaining `#NAME?` tail:
the engineering conversions (BIN2DEC/HEX2DEC/
CONVERT/COMPLEX/IM*), SUMX2MY2/SUMX2PY2/SUMXMY2,
RANDARRAY and ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE.
This batch builds the whole engineering family —
the 12 base conversions, CONVERT, COMPLEX and the
full IM* complex family, 41 functions
(KNOWN_FUNCTIONS 413 → 454) in both engines with
identical semantics. The batch list named
IMQUOTIENT and IMCOTH but not IMDIV: IMDIV is
Excel's actual quotient function, so it lands
too; IMQUOTIENT/IMCOTH are not Excel or
LibreOffice functions (`#NAME?` there in both
spellings and both formats, verified) and
calculate in Sangam only, so a sheet using them
reads `#NAME?` in Excel/LibreOffice — recorded,
not hidden. Nothing verified in Phase 30–44 was
repeated.

## What landed

### 1. Base conversions

BIN2DEC/BIN2HEX/BIN2OCT, DEC2BIN/DEC2HEX/DEC2OCT,
HEX2BIN/HEX2DEC/HEX2OCT, OCT2BIN/OCT2DEC/OCT2HEX.
Values are two's complement at a fixed width
(binary 10 bits, octal 30, hex 40): a full-width
value with its top bit set is negative
(`BIN2DEC("1111111111")` is -1, `HEX2DEC` reaches
-549755813888) and a negative answer is always
the 10-character complement, places validated but
ignored (all verified). Places must be 1..10 and
at least the answer's length; bad digits, more
than 10 characters, out-of-range values (including
a hex/octal value too wide for a binary/octal
answer, e.g. `HEX2BIN("200")`) and bad places are
`#NUM!` (Excel; LibreOffice Err:502). Numeric
text and TRUE count as input, DEC2* truncates,
non-numeric DEC input is `#VALUE!`, and an empty
string reads 0 (verified).

### 2. CONVERT

The full documented unit table — mass, distance,
time, pressure, force, energy, power, magnetism,
temperature, volume, area, information and speed,
154 spellings with their aliases — plus the
LibreOffice spellings `pond` and `acre`. Metric
prefixes (Y…y, `da`/`e` for deka) prepend to the
units that support them and square/cube with
area/volume units (`km2`, `km3`, verified); binary
prefixes (ki…Yi) work on bit/byte only
(`CONVERT(256,"Gibit","Mibyte")` is 32768,
verified). Exact spellings win first, so `min` is
a minute, `c` a calorie and `h` horsepower while
`ms`/`cm`/`hm` read their prefixes. Temperature
is affine through Celsius (C/F/K/Rank/Reau), and
only the kelvin takes a prefix (`kK`, verified).
An unknown unit, an incompatible pair, a prefix
on a refusing unit or a binary prefix outside
information is `#N/A` (Excel; LibreOffice
Err:502). Factors are the exact definitions;
LibreOffice 24.2.7.2 carries slightly stale
constants for a few units (lbm, slug, stone, atm,
mmHg/Torr, psi, lbf, pond, thermodynamic/IT
calorie, eV, HP/PS, BTU, bushel, GRT, ell) and
wrong ones for `flb` (it answers the
foot-poundal, 0.04214 J, for the foot-pound,
1.35582 J) and `MTON` (0.025 ft3 for the
40 ft3 measurement ton) — Excel/exact wins, all
verified by conversion. `ly`/`pc` keep the
LibreOffice/legacy constants (9.460528e15 m,
3.08567785708313e16 m). Excel spellings
LibreOffice does not calculate (`Picapt`,
`Picapt2/3`, `p` for pascal) calculate here.

### 3. COMPLEX and the IM* family

COMPLEX(real, imag, [suffix]) with suffix `i`
(default) or `j`, anything else `#VALUE!`
(verified). The text form is 15 significant
digits, plain between 1e-4 and 1e15 and
scientific outside (`1e+20+i`, `1e-05+i`,
verified), a coefficient of 1 omitted (`1+i`,
`2+i` from IMSQRT — LibreOffice writes `2+1i`
from IMSQRT/IMPOWER, Excel wins), and the first
argument's suffix wins in IMSUM/IMPRODUCT/IMSUB/
IMDIV (verified). IMABS/IMREAL/IMAGINARY/
IMARGUMENT (zero is `#NUM!`)/IMCONJUGATE, IMEXP,
IMLN/IMLOG10/IMLOG2 (principal values), IMPOWER
(real exponent; zero to a non-positive power is
`#NUM!`), IMSUM/IMPRODUCT (variadic), IMSUB,
IMDIV and IMQUOTIENT (same quotient, Sangam
only), IMSQRT (principal root), and the trig/
hyperbolic set IMSIN/IMCOS/IMTAN/IMSINH/IMCOSH/
IMSEC/IMCSC/IMCOT/IMSECH/IMCSCH plus IMCOTH
(Sangam only). Parsing is strict — no spaces,
suffix `i`/`j` only, scientific notation in
either part (verified); unparsable text, division
by zero and overflow are `#NUM!` (Excel;
LibreOffice Err:502). Numbers and TRUE read as
real values.

### 4. File spelling

Everything is pre-2007 and rides bare in XLSX and
ODS — including IMSINH/IMCOSH/IMTAN/IMCOT/IMSEC/
IMCSC/IMSECH/IMCSCH, where bare calculates in
LibreOffice and `_xlfn.` reads `#NAME?` there
(verified both ways). IMQUOTIENT/IMCOTH ride bare
too and read `#NAME?` in Excel/LibreOffice, as
recorded above. Existing defined names / LET
variables with the new spellings keep their
meaning and win at call time; authoring new ones
is refused as formula words, as with P36–P44.

## Evidence

- Focused: `tests/test_p45_office.py` (12 tests).
- Neighbours isolated (`/dev/shm/p45off`, run with
  `~/workspace/sangam/.venv-linux/bin/python` from
  the worktree — the worktree carries no venv):
  P45–P40 office **74 passed**, P39–P30 office
  **122 passed**, P29–P10 office/sheet **208
  passed**. Total office evidence **404 passed, 0
  failed**.
- Parity probe (not committed): 158 formulas
  through the Python and JS engines — **0
  differences**, including error codes, complex
  text character for character and CONVERT
  factors.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (the same 60
  formulas) → LibreOffice calculates every one to
  the same value from both formats except the
  recorded deviations below; its XLSX→ODS and
  ODS→XLSX conversions re-import into Sangam with
  every formula intact and correct (0 diffs).
- `git diff --check` clean; ruff on the new tests
  clean; ruff on touched Python: 1 pre-existing
  error (PLR0917 on `sort_range`, present on base,
  as in P38–P44), none new; `node --check` clean
  on the JS mirror.
- No UI surface changed, so no browser probe was
  run; the browser engine is covered by the JS
  mirror test (23 formulas) and the parity probe.

## Honest leftovers

- Excel wins where LibreOffice deviates
  (verified): the `#NUM!`/`#N/A` error codes
  (LibreOffice Err:502); the exact CONVERT
  factors in §2, including `flb`/`MTON`; the
  omitted complex coefficient of 1 in
  IMSQRT/IMPOWER answers. IMCSC/IMCSCH answers
  can differ from LibreOffice in the last of the
  15 digits (division rounding); both Sangam
  engines agree character for character.
- IMQUOTIENT and IMCOTH calculate in Sangam only
  and read `#NAME?` in Excel/LibreOffice files;
  IMDIV is the portable quotient spelling.
- Still `#NAME?`, not in this slice:
  SUMX2MY2/SUMX2PY2/SUMXMY2, RANDARRAY and
  ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE name
  possible next slices. The everyday tail is now
  very thin.

## For the coordinator (RESUME Phase 45 wording)

P45-OFFICE: the engineering conversions recorded
in P44 land — the 12 base conversions
(BIN2DEC…OCT2HEX, two's complement at 10/30/40
bits, places rules), CONVERT (the full documented
unit table, 154 spellings, metric prefixes
squaring/cubing with area/volume, binary prefixes
on bit/byte, affine temperature, `#N/A` for
unknown/incompatible), COMPLEX and the full IM*
family (IMABS…IMSQRT with IMSINH/IMCOSH/IMTAN/
IMCOT/IMSEC/IMCSC/IMSECH/IMCSCH), IMDIV included;
IMQUOTIENT/IMCOTH calculate in Sangam only
(`#NAME?` in Excel/LibreOffice, verified). 41
functions, both engines, identical semantics
(KNOWN_FUNCTIONS 413 → 454). Everything rides bare
in XLSX and ODS, verified against LibreOffice
24.2.7.2 both ways; Excel wins on the recorded
error codes, exact CONVERT factors (LibreOffice
`flb`/`MTON` wrong) and the omitted complex
coefficient of 1. Counts stay 729/4/0. Evidence:
404 office tests passed incl. 12 new, 158-formula
Py↔JS parity 0 diffs, LibreOffice round-trips
both directions (60 formulas, re-import 0 diffs).
