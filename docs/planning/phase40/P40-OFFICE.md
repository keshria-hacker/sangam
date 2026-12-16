# P40-OFFICE — regression family + hyperbolic/math/text tail

Branch `p40-office`, base `a3f86896` (Phase 39 complete
+ late defect fixes).
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676)
are untouched. No push, no packaging, flagged
decisions and the language hold untouched. No UI
surface change (the grid already shows computed values
and spills arrays; the new functions simply calculate
and TREND/GROWTH/LINEST/LOGEST spill like MODE.MULT);
DESIGN.md untouched. RESUME/CODEX_PROGRESS not edited
(coordinator consolidates); CHANGELOG gained a Phase 40
in-progress bullet (behaviour changed), ARCHITECTURE
unchanged (no architecture change).

## Audit

P39-OFFICE closed the classic financial/statistical
tail and recorded the next slices: "the bond-coupon
family (PRICE/YIELD/ACCRINT/COUP*/DURATION/MDURATION/
ODD*), distribution functions (NORM.*/T.DIST/…),
regression (SLOPE/INTERCEPT/CORREL/FORECAST/TREND/
LINEST) and the remaining math/text tail (SINH family,
ROMAN/ARABIC, BASE/DECIMAL, BIT*) were audited as
absent but not built". This batch builds the regression
slice plus the math/text tail — 48 functions, all
verified absent from `KNOWN_FUNCTIONS` on the base
(248 → 296) — in both engines with identical
semantics. Nothing verified in Phase 37–39 was
repeated. The bond-coupon and distribution families
remain the recorded next slices.

## What landed

### 1. Regression

`SLOPE`, `INTERCEPT`, `CORREL`, `RSQ`, `STEYX`,
`FORECAST`, `FORECAST.LINEAR`, `TREND`, `GROWTH`,
`LINEST`, `LOGEST`, `COVAR`, `COVARIANCE.P`,
`COVARIANCE.S`, `STANDARDIZE`, `FISHER`, `FISHERINV`.
Paired data drops a pair with text/blank on either
side (verified); different shapes are `#N/A` (Excel;
LibreOffice Err:502), no spread `#DIV/0!`. LINEST/
LOGEST/TREND/GROWTH do multiple regression by modified
Gram–Schmidt QR in both engines: coefficients in
reverse variable order, standard errors, r², se_y, F,
df, ss_reg/ss_resid; a collinear column drops with
coefficient and standard error 0 (Excel's rule); no
constant forces intercept 0 with `#N/A` intercept
error and uncentred r²; a two-point exact fit reads
se/se_y 0, F `#N/A`, df 0 (all verified). LOGEST/
GROWTH fit in log space (y ≤ 0 is `#NUM!`),
exponentiating coefficients only. A single-row
known_y reads known_x rows as variables. Bare
TREND/GROWTH/LINEST/LOGEST spill (added to both
engines' spill candidate lists).

### 2. Hyperbolic / reciprocal trig

`SINH`, `COSH`, `TANH`, `ASINH`, `ACOSH`, `ATANH`,
`SEC`, `CSC`, `COT`, `SECH`, `CSCH`, `COTH`, `ACOT`
(range (0, π)), `ACOTH`. Domain errors are `#NUM!`,
poles `#DIV/0!` (Excel; LibreOffice spells COTH/CSCH
at 0 `#NUM!`).

### 3. Math/text tail

`SQRTPI`, `FACTDOUBLE`, `MULTINOMIAL`, `SERIESSUM`,
`COMBINA`, `PERMUTATIONA`, `ROMAN` (all five forms —
each form adds its verified subtractive denomination
pairs: form 1 VL/VC/LD/LM, 2 IL/IC/XD/XM, 3 VD/VM,
4 ID/IM, greedy), `ARABIC` (empty 0, leading minus
accepted as Excel does — LibreOffice refuses it; only
a power of ten subtracts, so ID is 499 and VX is
`#VALUE!`), `BASE`/`DECIMAL` (radix 2–36; BASE
minimum length capped at 255 as Excel does —
LibreOffice pads to 300, verified), `BITAND`/`BITOR`/
`BITXOR`/`BITLSHIFT`/`BITRSHIFT` (negative shift
reverses direction; inputs and results capped at
2^48−1 as Excel does — LibreOffice answers 2^48 for
BITLSHIFT(1,48), verified), `UNICHAR`/`UNICODE`
(astral code points work; 0, surrogates and empty are
`#VALUE!`).

### 4. File spelling, verified against LibreOffice

- XLSX: `FORECAST.LINEAR`, `COVARIANCE.P/.S`,
  `SEC`/`CSC`/`COT`/`SECH`/`CSCH`/`COTH`/`ACOT`/
  `ACOTH`, `COMBINA`, `PERMUTATIONA`, `ARABIC`,
  `BASE`, `DECIMAL`, `BIT*`, `UNICHAR`, `UNICODE`
  ride `_xlfn.` (bare they read `#NAME?` in
  LibreOffice, verified); the other 27 ride bare.
- ODS: `FORECAST.LINEAR` and `COVARIANCE.P/.S` ride
  `COM.MICROSOFT.*`; the rest are native there and
  ride bare. LibreOffice calculates all of them there
  (verified).
- Existing defined names / LET variables with the new
  spellings (`Slope`, `Roman` the LAMBDAs) keep their
  meaning and win at call time; authoring new ones is
  refused as formula words, as with P36–P39.

## Evidence

- Focused: `tests/test_p40_office.py` (14 tests).
- Neighbours isolated (`/dev/shm/s40off`, `s40off2`):
  P40–P30 office **136 passed**, P29–P11 office + P10
  sheet **208 passed**. Total office evidence **344
  passed, 0 failed**.
- Parity probe (not committed): 83 formulas through
  the Python and JS engines — **0 differences**,
  including error codes, LINEST stats and spill.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (13 formulas across
  the family) → LibreOffice calculates every one to
  the same value from both formats; its ODS and XLSX
  conversions re-import into Sangam with every formula
  intact and correct. Probe files (115 + 185 formulas)
  read back from LibreOffice supplied the expected
  values, ROMAN forms and error-code differences.
- `git diff --check` clean; ruff on touched Python:
  1 pre-existing error (PLR0917 on `sort_range`,
  present on base, as in P38/P39), none new; new test
  file clean; `node --check` clean on the JS mirror.
- No UI surface changed, so no browser probe was run;
  the browser engine is covered by the JS mirror test
  (42 formulas incl. bare LINEST spill) and the parity
  probe.

## Honest leftovers

- Still `#NAME?`, not in this slice: the bond-coupon
  family (PRICE/YIELD/ACCRINT/COUP*/DURATION/
  MDURATION/ODD*) and distribution functions
  (NORM.*/T.DIST/BINOM.DIST/…), plus DOLLAR/FIXED;
  they name the next slices. `_xlfn.` spelling still
  not verified against real Excel, as before.
- LINEST F for a perfect multi-variable fit is a huge
  finite number from residual noise in both Excel and
  LibreOffice (1.49e30 there); Sangam's magnitude
  differs and is not pinned. An exactly-zero residual
  reads `#DIV/0!`.
- ARABIC validation is the power-of-ten-subtracts rule
  plus character/length checks; exotic orderings
  (IXI and friends) are not exhaustively verified
  against Excel.
- TREND/GROWTH with a non-numeric new_x cell puts a
  `#VALUE!` element in the array (displayed as the
  error; SUM over it ignores text where Excel would
  propagate). Known-y/known-x text rows are dropped
  before fitting, as the simple pair functions do.

## For the coordinator (RESUME Phase 40 wording)

P40-OFFICE: the P39-recorded regression + math/text
slices close — SLOPE/INTERCEPT/CORREL/RSQ/STEYX/
FORECAST(.LINEAR)/TREND/GROWTH/LINEST/LOGEST (multiple
regression, full stats, collinear columns dropped,
arrays spill), COVAR/COVARIANCE.P/.S, STANDARDIZE,
FISHER/FISHERINV, SINH/COSH/TANH/ASINH/ACOSH/ATANH,
SEC/CSC/COT/SECH/CSCH/COTH/ACOT/ACOTH, SQRTPI,
FACTDOUBLE, MULTINOMIAL, SERIESSUM, COMBINA,
PERMUTATIONA, ROMAN (5 forms)/ARABIC, BASE/DECIMAL,
BITAND/BITOR/BITXOR/BITLSHIFT/BITRSHIFT,
UNICHAR/UNICODE — 48 functions, both engines,
identical semantics (KNOWN_FUNCTIONS 248 → 296).
XLSX `_xlfn.` / ODS `COM.MICROSOFT.` spellings verified
against LibreOffice 24.2.7.2 both ways; BIT ceiling,
BASE length cap, ARABIC minus and error codes follow
Excel where LibreOffice deviates (recorded). Counts
stay 729/4/0. Evidence: 344 office tests passed incl.
14 new, 83-formula Py↔JS parity 0 diffs, LibreOffice
round-trips both directions.
