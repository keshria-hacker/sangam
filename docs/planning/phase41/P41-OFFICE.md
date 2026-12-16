# P41-OFFICE — distribution family + tests + DOLLAR/FIXED

Branch `p41-office`, base `7c43bccf` (Phase 40 COMPLETE).
Counts stay **729 Implemented / 4 Partially / 0 Not
implemented**; the 4 Partials (SG-0095/0184/0189/0676)
are untouched. No push, no packaging, flagged
decisions and the language hold untouched. No UI
surface change (the grid already shows computed values;
the new functions simply calculate); DESIGN.md
untouched. RESUME/CODEX_PROGRESS/CHANGELOG/ARCHITECTURE
not edited (coordinator consolidates).

## Audit

P40-OFFICE recorded the next slices: "the bond-coupon
family (PRICE/YIELD/ACCRINT/COUP*/DURATION/MDURATION/
ODD*) and distribution functions (NORM.*/T.DIST/
BINOM.DIST/…), plus DOLLAR/FIXED". This batch builds
the distribution slice plus DOLLAR/FIXED — 75
functions, all verified absent from `KNOWN_FUNCTIONS`
on the base (296 → 371) — in both engines with
identical semantics. Nothing verified in Phase 37–40
was repeated. The bond-coupon family remains the
recorded next slice.

## What landed

### 1. Distributions, modern and legacy spellings

`NORM.DIST/.S.DIST/.INV/.S.INV`, `LOGNORM.DIST/.INV`,
`T.DIST/.RT/.2T`, `T.INV/.2T`, `CHISQ.DIST/.RT`,
`CHISQ.INV/.RT`, `F.DIST/.RT`, `F.INV/.RT`,
`BINOM.DIST/.RANGE/.INV`, `POISSON.DIST`, `EXPON.DIST`,
`GAMMA.DIST/.INV`, `GAMMALN` + `GAMMALN.PRECISE`,
`GAMMA`, `BETA.DIST/.INV` (with A/B bounds),
`WEIBULL.DIST`, `HYPGEOM.DIST`, `NEGBINOM.DIST`, and
the legacy `NORMDIST`, `NORMSDIST`, `NORMINV`,
`NORMSINV`, `LOGNORMDIST`, `LOGINV`, `TDIST`, `TINV`,
`CHIDIST`, `CHIINV`, `FDIST`, `FINV`, `BINOMDIST`,
`CRITBINOM`, `POISSON`, `EXPONDIST`, `GAMMADIST`,
`GAMMAINV`, `BETADIST`, `BETAINV`, `WEIBULL`,
`HYPGEOMDIST`, `NEGBINOMDIST`. Both engines run the
same Lanczos log-gamma, incomplete-gamma (series +
continued fraction) and incomplete-beta arithmetic,
Acklam + Halley for the normal inverse and bisection
inverses for T/CHISQ/F/GAMMA/BETA, so they agree to
the last digits. Right tails are computed directly
from the incomplete beta/gamma, never `1 - cdf` (that
cancelled CHISQ.TEST's 2.55e-25 to 0 — caught in
verification and fixed in both engines). Integer
arguments (df, trials, counts) truncate as Excel
does; domain errors are `#NUM!`.

### 2. Confidence, tests, PROB

`CONFIDENCE.NORM`, `CONFIDENCE.T`, legacy
`CONFIDENCE`, `Z.TEST`/`ZTEST`, `T.TEST`/`TTEST`
(paired, equal-variance, Welch — the Welch df stays
fractional, verified; truncating it moves the
p-value in the third decimal), `CHISQ.TEST`/`CHITEST`,
`F.TEST`/`FTEST`, and `PROB` (probabilities must sum
to 1, mismatched ranges `#N/A`).

### 3. ERF/ERFC and DOLLAR/FIXED

`ERF` (one- and two-argument), `ERFC`,
`ERF.PRECISE`, `ERFC.PRECISE`, `DOLLAR` and `FIXED`
(half-away decimal rounding, thousands separators,
negative decimals, no-commas form; a rounded-to-zero
negative shows no minus, as LibreOffice does).

### 4. File spelling, verified against LibreOffice

- XLSX: the 39 modern distribution/test spellings
  plus `ERF.PRECISE`/`ERFC.PRECISE` ride `_xlfn.`
  (bare they read `#NAME?` in LibreOffice, verified);
  `BINOM.DIST.RANGE` is preserved under `_xlfn.` but
  LibreOffice 24.2 cannot calculate it there yet
  (`#NAME?`, verified — Excel/Sangam read it back).
  Legacy spellings, `ERF`/`ERFC`, `DOLLAR`/`FIXED`,
  `GAMMALN` and `PROB` ride bare.
- ODS: modern spellings ride `COM.MICROSOFT.*`
  (LibreOffice calculates them, verified) except
  `BINOM.DIST.RANGE` and `GAMMA`, native there and
  bare. The legacy `NORMSDIST`/`NORMSINV`/`TDIST`/
  `CHIDIST`/`CHIINV`/`FDIST`/`FINV`/`CHITEST` ride
  `LEGACY.*` (bare `CHIDIST`/`CHIINV`/`NORMSDIST`/
  `NORMSINV`/`CHITEST` read `#NAME?` there, and bare
  ODS `FDIST`/`FINV` mean the modern `F.DIST`/`F.INV`
  left tail, not the legacy right tail — all
  verified). ODS import maps `LEGACY.*` back and
  reads native `FDIST`/`FINV` as `F.DIST`/`F.INV`
  (`document.py`), so a LibreOffice-written ODS
  keeps each tail straight.
- Existing defined names / LET variables with the new
  spellings (`Gamma`, `Dollar` the LAMBDAs) keep
  their meaning and win at call time; authoring new
  ones is refused as formula words, as with P36–P40.

## Evidence

- Focused: `tests/test_p41_office.py` (12 tests).
- Neighbours isolated (`/dev/shm/p41off`, `p41off2`):
  P41–P30 office **148 passed**, P29–P11 office + P10
  sheet **208 passed**. Total office evidence **356
  passed, 0 failed**.
- Parity probe (not committed): 122 formulas through
  the Python and JS engines — **0 differences**,
  including error codes and DOLLAR/FIXED text.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (30 formulas across
  the family) → LibreOffice calculates every one to
  the same value from both formats (except
  BINOM.DIST.RANGE in XLSX, `#NAME?` there as
  recorded; it calculates from ODS); its XLSX and
  ODS conversions re-import into Sangam with every
  formula intact and correct, including the
  LEGACY.*/native-FDIST/FINV ODS spellings. Probe
  files (125 + 50 + 41 formulas) read back from
  LibreOffice supplied the expected values, spellings
  and error-code differences.
- `git diff --check` clean; ruff on touched Python:
  1 pre-existing error (PLR0917 on `sort_range`,
  present on base, as in P38–P40), none new; new test
  file clean; `node --check` clean on the JS mirror.
- No UI surface changed, so no browser probe was run;
  the browser engine is covered by the JS mirror test
  (43 formulas) and the parity probe.

## Honest leftovers

- Still `#NAME?`, not in this slice: the bond-coupon
  family (PRICE/YIELD/ACCRINT/COUP*/DURATION/
  MDURATION/ODD*); it names the next slice. `_xlfn.`
  spelling still not verified against real Excel, as
  before.
- Excel wins where LibreOffice deviates (verified):
  domain errors `#NUM!` not `#VALUE!`;
  `LOGNORM.DIST` x≤0 and `EXPON.DIST` x<0 are
  `#NUM!`, not 0; `NEGBINOM.DIST` p=1 is `#NUM!`;
  `BETADIST` x outside [A,B] is `#NUM!`, not 0;
  `DOLLAR(1.005,2)` rounds half-away on the decimal
  spelling ($1.01; LibreOffice $1.00).
- `POISSON.DIST` mean 0 answers the mathematical
  pmf/cdf (1 at k=0); LibreOffice refuses it
  (`#VALUE!`). `CONFIDENCE.T` size 1 is `#NUM!`
  (LibreOffice `#DIV/0!`). `PROB` with upper < lower
  sums between the bounds, as LibreOffice does.
  `DOLLAR`/`FIXED` decimals are capped at ±100
  (`#VALUE!` beyond; LibreOffice refuses 300 too).
- LibreOffice converts an ODS `BINOM.DIST.RANGE` to
  XLSX as `B(…)`; Sangam does not map `B(` back
  (a defined name could own that spelling), so that
  one conversion path reads `#NAME?` here. The ODS
  and `_xlfn.` spellings round-trip.
- Discrete pmfs run through exp(log-gamma), so an
  exact-binary answer like BINOM.DIST cdf 0.828125
  can read 0.8281250000000023 — inside 1e-14, not
  bit-exact.

## For the coordinator (RESUME Phase 41 wording)

P41-OFFICE: the P40-recorded distribution slice +
DOLLAR/FIXED close — NORM/LOGNORM/T/CHISQ/F/BINOM
(.RANGE/.INV)/POISSON/EXPON/GAMMA(.DIST/.INV/GAMMALN)/
BETA/WEIBULL/HYPGEOM/NEGBINOM distributions in modern
and legacy spellings, CONFIDENCE.NORM/.T, Z.TEST/
T.TEST/CHISQ.TEST/F.TEST/PROB, ERF/ERFC(.PRECISE),
DOLLAR/FIXED — 75 functions, both engines, identical
semantics (KNOWN_FUNCTIONS 296 → 371), right tails
computed directly so far-tail p-values survive.
XLSX `_xlfn.` / ODS `COM.MICROSOFT.` + `LEGACY.*`
spellings verified against LibreOffice 24.2.7.2 both
ways (BINOM.DIST.RANGE preserved-only in XLSX there,
native in ODS); Excel wins on domain error codes and
the recorded edges. Counts stay 729/4/0. Evidence:
356 office tests passed incl. 12 new, 122-formula
Py↔JS parity 0 diffs, LibreOffice round-trips both
directions. Bond-coupon family is the next slice.
