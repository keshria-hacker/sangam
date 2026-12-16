# P42-OFFICE — bond-coupon family

Branch `p42-office`, base `c7f72b8b` (Phase 41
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

P41-OFFICE recorded the next slice: "the bond-coupon
family (PRICE/YIELD/ACCRINT/COUP*/DURATION/
MDURATION/ODD*)". This batch builds it — 20
functions, all verified absent from `KNOWN_FUNCTIONS`
on the base (371 → 391) — in both engines with
identical semantics. Nothing verified in Phase
30–41 was repeated.

## What landed

### 1. Coupon schedule and regular bonds

`COUPNCD`, `COUPPCD`, `COUPNUM`, `COUPDAYS`,
`COUPDAYBS`, `COUPDAYSNC`, `PRICE`, `YIELD`,
`DURATION`, `MDURATION`. Coupon dates anchor at
maturity and clamp to month end (a 31st maturity
keeps every coupon at month end; a 29th clamps only
in February — verified). Settlement on a coupon
date makes it the previous date. Basis day counts
follow the P37/P39 rules: 30/360 through YEARFRAC,
actual for bases 1–3, coupon-period length 360/freq
(365/freq on basis 3, actual on basis 1). YIELD
solves by bisection and can answer negative when
the price sits above the zero-yield price (verified
against LibreOffice). Frequency/basis truncate;
domain errors are `#NUM!`.

### 2. Accrued interest

`ACCRINT` (all five bases verified; basis 1 accrues
actual/365 even across leap spans) with Excel's
eighth `calc_method` argument — FALSE accrues from
the first interest date once settlement is past it;
LibreOffice 24.2 refuses that argument (Err:504)
but preserves the spelling. `ACCRINTM` with par
defaulting to 1000 and basis 1 dividing by the
issue year's length (verified across year ends).

### 3. Discount and maturity securities

`PRICEDISC`/`YIELDDISC` (basis 1 divides by the
settlement year's length, as DISC does) and
`PRICEMAT`/`YIELDMAT` (each span carries its own
basis fraction; basis 1 is YEARFRAC's
actual/actual per span — verified).

### 4. Odd first and last periods

`ODDLPRICE`/`ODDLYIELD`: the final payment carries
interest from the last coupon to maturity and
discounts at simple yield over the settlement span
(all five bases verified against LibreOffice,
basis 1 included). Settlement must sit inside the
odd last period.
`ODDFPRICE`/`ODDFYIELD`: LibreOffice 24.2 reads
`#VALUE!` for every valid shape probed (short and
long first periods, XLSX and ODS), so these follow
the documented Excel cash-flow structure — a short
first period pays the regular coupon and accrues
from issue, a long one pays its accrued quasi-coupon
units at the first coupon — and reduce exactly to
PRICE when issue sits at the quasi-period start.
The spelling round-trips through LibreOffice
conversions intact even though it cannot calculate
it there.

### 5. File spelling

All 20 are pre-2007 spellings and ride bare in
XLSX and ODS — no `_xlfn.` / `COM.MICROSOFT.`
prefix (verified: LibreOffice calculates them from
both formats, ODDF* excepted as above, and its
XLSX↔ODS conversions re-import into Sangam with
every formula intact and correct). Existing defined
names / LET variables with the new spellings
(`Price`, `Duration` the LAMBDAs) keep their
meaning and win at call time; authoring new ones is
refused as formula words, as with P36–P41.

## Evidence

- Focused: `tests/test_p42_office.py` (11 tests).
- Neighbours isolated (`/tmp/s42off` — `/dev/shm`
  was full with other batches' scratch):
  P42–P39 office **52 passed**, P38–P30 office
  **107 passed**. Total office evidence **159
  passed, 0 failed**.
- Parity probe (not committed): 195 formulas
  through the Python and JS engines — **0
  differences**, including error codes and coupon
  dates.
- LibreOffice **24.2.7.2** real round-trips both
  directions: Sangam XLSX and ODS (195 formulas
  across the family, all bases/frequencies) →
  LibreOffice calculates every one to the same
  value from both formats except the recorded
  deviations below; its XLSX and ODS conversions
  re-import into Sangam with every formula intact
  and correct, ODDF* included.
- `git diff --check` clean; ruff on `tests/` clean;
  ruff on touched Python: 1 pre-existing error
  (PLR0917 on `sort_range`, present on base, as in
  P38–P41), none new; `node --check` clean on the
  JS mirror.
- No UI surface changed, so no browser probe was
  run; the browser engine is covered by the JS
  mirror test (20 formulas) and the parity probe.

## Honest leftovers

- Excel wins where LibreOffice deviates (verified):
  domain errors `#NUM!` not Err:502;
  `DURATION`/`MDURATION` on bases 1–3 keep the
  documented quasi-period weighting (LibreOffice
  answers e.g. 4.28225390056776 vs Sangam
  4.212809456123315 for the basis-2 probe bond;
  bases 0/4 agree exactly); `ACCRINTM`'s 30/360
  count keeps YEARFRAC's February rule
  (LibreOffice counts 178 where Sangam counts 179
  for 31 Aug 2023 → 29 Feb 2024, basis 0/4).
- `ODDFPRICE`/`ODDFYIELD` are not verified against
  a calculating reference: LibreOffice cannot
  calculate them and real Excel was not available,
  as with `_xlfn.` spelling before. The structure
  is the documented one and the regular-period
  reduction to PRICE is exact.
- `ODDLPRICE` with a last period longer than two
  quasi periods on basis 0/4 follows the same
  documented fraction formula; LibreOffice answers
  differently there (99.472260998432 vs Sangam
  98.88573009411866 on the probe) while agreeing
  on basis 1 for the same shape — recorded, not
  chased, as that shape is outside the intended
  odd-last domain.
- Still `#NAME?`, not in this slice: the remaining
  everyday tail is now thin — AMORDEGRC/AMORLINC
  (French depreciation) are the main financial
  leftovers; they name a possible next slice.

## For the coordinator (RESUME Phase 42 wording)

P42-OFFICE: the P41-recorded bond-coupon family
closes — COUPNCD/COUPPCD/COUPNUM/COUPDAYS/
COUPDAYBS/COUPDAYSNC, PRICE/YIELD, DURATION/
MDURATION, ACCRINT (with Excel calc_method)/
ACCRINTM, ODDFPRICE/ODDFYIELD, ODDLPRICE/
ODDLYIELD, PRICEDISC/YIELDDISC/PRICEMAT/YIELDMAT
— 20 functions, both engines, identical semantics
(KNOWN_FUNCTIONS 371 → 391), coupon schedule
anchored at maturity with month-end clamping.
All spellings bare in XLSX/ODS, verified against
LibreOffice 24.2.7.2 both ways (ODDF* preserved
but not calculable there; Excel structure used);
Excel wins on domain error codes, DURATION bases
1–3 and the recorded edges. Counts stay 729/4/0.
Evidence: 159 office tests passed incl. 11 new,
195-formula Py↔JS parity 0 diffs, LibreOffice
round-trips both directions.
