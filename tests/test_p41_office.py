"""P41-OFFICE: distribution family + tests + DOLLAR/FIXED.

The P40-recorded leftovers named the bond-coupon family,
distribution functions (NORM.*/T.DIST/…) and DOLLAR/FIXED.
This batch builds the distribution slice plus DOLLAR/FIXED
— 75 functions, modern and legacy spellings, in both
engines: NORM.DIST/.S.DIST/.INV/.S.INV, LOGNORM.DIST/.INV,
T.DIST/.RT/.2T, T.INV/.2T, CHISQ.DIST/.RT, CHISQ.INV/.RT,
F.DIST/.RT, F.INV/.RT, BINOM.DIST/.RANGE/.INV,
POISSON.DIST, EXPON.DIST, GAMMA.DIST/.INV, GAMMALN
(.PRECISE), GAMMA, BETA.DIST/.INV, WEIBULL.DIST,
HYPGEOM.DIST, NEGBINOM.DIST, CONFIDENCE.NORM/.T, Z.TEST,
T.TEST, CHISQ.TEST, F.TEST, PROB, the legacy NORMDIST…
FTEST spellings, ERF/ERFC (.PRECISE), DOLLAR and FIXED.
The bond-coupon family remains the recorded next slice.

Expected values verified against LibreOffice 24.2.7.2
conversions both directions. Where Excel and LibreOffice
differ, Excel wins: domain errors are #NUM! (LibreOffice
spells most #VALUE!), LOGNORM.DIST x<=0 / EXPON.DIST x<0
are #NUM! (LibreOffice answers 0), NEGBINOM.DIST p=1 is
#NUM!. Modern spellings ride _xlfn. in XLSX (bare they
read #NAME? in LibreOffice, verified; BINOM.DIST.RANGE
is preserved there but LibreOffice cannot calculate it
yet) and COM.MICROSOFT.* in ODS, except BINOM.DIST.RANGE
and GAMMA which are native in ODS and ride bare; the
legacy NORMSDIST/NORMSINV/TDIST/CHIDIST/CHIINV/FDIST/
FINV/CHITEST ride LEGACY.* in ODS, whose bare FDIST/FINV
mean the modern left tail (import maps them back).
"""
from __future__ import annotations

import io
import json
import math
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _cells():
    cells = {}
    for col, vals in (("A", [1, 2, 3, 4, 5]),
                      ("B", [2, 4, 5, 4, 7]),
                      ("C", [10, 20, 30, 40, 50]),
                      ("D", [0.1, 0.2, 0.3, 0.25, 0.15])):
        for i, v in enumerate(vals, 1):
            cells[f"{col}{i}"] = {"v": str(v)}
    return cells


def _book(formulas, extra=None):
    cells = _cells()
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"K{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _value(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book([formula]))[0].get("K1")


def _close(formula, expected):
    result = _value(formula)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ------------------------------------------------ normal/lognormal
def test_normal_family():
    _close("=NORM.S.DIST(1,TRUE)", 0.841344746068543)
    _close("=NORM.S.DIST(1,FALSE)", 0.241970724519143)
    assert _value("=NORM.S.DIST(0,TRUE)") == 0.5
    _close("=NORM.DIST(42,40,1.5,TRUE)", 0.908788780274132)
    _close("=NORM.DIST(42,40,1.5,FALSE)", 0.109340049783996)
    _close("=NORM.S.INV(0.975)", 1.95996398454005)
    _close("=NORM.S.INV(0.001)", -3.09023230616781)
    _close("=NORM.S.INV(0.0000000001)", -6.36134090240406)
    _close("=NORM.INV(0.975,40,1.5)", 42.9399459768101)
    _close("=LOGNORM.DIST(4,3.5,1.2,TRUE)",
           0.0390835557068005)
    _close("=LOGNORM.DIST(4,3.5,1.2,FALSE)",
           0.0176175966818192)
    _close("=LOGNORM.INV(0.039084,3.5,1.2)", 4.00002521868064)
    # Legacy spellings are the same functions.
    _close("=NORMSDIST(1)", 0.841344746068543)
    _close("=NORMSINV(0.975)", 1.95996398454005)
    _close("=NORMDIST(42,40,1.5,TRUE)", 0.908788780274132)
    _close("=NORMINV(0.975,40,1.5)", 42.9399459768101)
    _close("=LOGNORMDIST(4,3.5,1.2)", 0.0390835557068005)
    _close("=LOGINV(0.039084,3.5,1.2)", 4.00002521868064)
    # Domain errors are #NUM! (Excel; LibreOffice #VALUE!).
    assert _value("=NORM.S.INV(0)") == "#NUM!"
    assert _value("=NORM.S.INV(1)") == "#NUM!"
    assert _value("=NORM.DIST(1,0,0,TRUE)") == "#NUM!"
    assert _value("=NORM.INV(0.5,0,-1)") == "#NUM!"
    # Excel #NUM! where LibreOffice answers 0 (verified).
    assert _value("=LOGNORM.DIST(0,3.5,1.2,TRUE)") == "#NUM!"


def test_t_chisq_f_families():
    _close("=T.DIST(1.5,10,TRUE)", 0.91774633677728)
    _close("=T.DIST(-1.5,10,TRUE)", 0.0822536632227202)
    _close("=T.DIST(1.5,10,FALSE)", 0.127444794287092)
    _close("=T.DIST.RT(1.5,10)", 0.0822536632227202)
    _close("=T.DIST.RT(-1,10)", 0.82955343384897)
    _close("=T.DIST.2T(1.5,10)", 0.16450732644544)
    _close("=T.INV(0.95,10)", 1.81246112281168)
    _close("=T.INV(0.001,3)", -10.2145318524073)
    _close("=T.INV.2T(0.05,10)", 2.22813885198628)
    assert _value("=T.INV.2T(1,10)") == 0
    _close("=CHISQ.DIST(10,5,TRUE)", 0.924764753853488)
    _close("=CHISQ.DIST(10,5,FALSE)", 0.0283345553417345)
    _close("=CHISQ.DIST.RT(10,5)", 0.0752352461465122)
    _close("=CHISQ.INV(0.95,5)", 11.0704976935164)
    _close("=CHISQ.INV.RT(0.05,5)", 11.0704976935164)
    assert _value("=CHISQ.INV(0,5)") == 0
    assert _value("=CHISQ.INV.RT(1,5)") == 0
    _close("=F.DIST(2,5,10,TRUE)", 0.835805049100261)
    _close("=F.DIST(2,5,10,FALSE)", 0.162005742180115)
    _close("=F.DIST.RT(2,5,10)", 0.164194950899739)
    _close("=F.INV(0.95,5,10)", 3.32583453041301)
    _close("=F.INV.RT(0.05,5,10)", 3.32583453041301)
    assert _value("=F.INV(0,5,10)") == 0
    # Degrees of freedom truncate, as Excel does.
    _close("=T.DIST(1.5,10.9,TRUE)", 0.91774633677728)
    _close("=CHISQ.DIST(10,5.9,TRUE)", 0.924764753853488)
    # Legacy right-tail spellings.
    _close("=TDIST(1.5,10,2)", 0.16450732644544)
    _close("=TDIST(1.5,10,1)", 0.0822536632227202)
    _close("=TINV(0.05,10)", 2.22813885198628)
    _close("=CHIDIST(10,5)", 0.0752352461465122)
    _close("=CHIINV(0.05,5)", 11.0704976935164)
    _close("=FDIST(2,5,10)", 0.164194950899739)
    _close("=FINV(0.05,5,10)", 3.32583453041301)
    assert _value("=T.DIST.2T(-1,10)") == "#NUM!"
    assert _value("=TDIST(-1,10,2)") == "#NUM!"
    assert _value("=TDIST(1,10,3)") == "#NUM!"
    assert _value("=CHISQ.DIST(-1,5,TRUE)") == "#NUM!"
    assert _value("=F.DIST(-1,5,10,TRUE)") == "#NUM!"
    assert _value("=T.INV(0,10)") == "#NUM!"
    assert _value("=CHISQ.INV(1,5)") == "#NUM!"


def test_discrete_families():
    _close("=BINOM.DIST(6,10,0.5,FALSE)", 0.205078125)
    _close("=BINOM.DIST(6,10,0.5,TRUE)", 0.828125)
    _close("=BINOM.DIST.RANGE(10,0.5,3,6)", 0.7734375)
    _close("=BINOM.DIST.RANGE(10,0.5,3)", 0.9453125)
    assert _value("=BINOM.INV(10,0.5,0.75)") == 6
    assert _value("=BINOM.INV(10,0.5,0)") == 0
    assert _value("=BINOM.INV(10,0.5,1)") == 10
    assert _value("=CRITBINOM(10,0.5,0.75)") == 6
    _close("=BINOMDIST(6,10,0.5,FALSE)", 0.205078125)
    _close("=POISSON.DIST(2,5,FALSE)", 0.0842243374885683)
    _close("=POISSON.DIST(2,5,TRUE)", 0.124652019483081)
    _close("=POISSON(2,5,FALSE)", 0.0842243374885683)
    _close("=HYPGEOM.DIST(1,4,8,20,FALSE)",
           0.363261093911249)
    _close("=HYPGEOM.DIST(1,4,8,20,TRUE)",
           0.465428276573787)
    _close("=HYPGEOMDIST(1,4,8,20)", 0.363261093911249)
    _close("=NEGBINOM.DIST(10,5,0.25,FALSE)",
           0.0550486603751779)
    _close("=NEGBINOM.DIST(10,5,0.25,TRUE)",
           0.313514058478177)
    _close("=NEGBINOMDIST(10,5,0.25)", 0.0550486603751779)
    # Integer arguments truncate.
    _close("=BINOM.DIST(6.9,10.9,0.5,FALSE)", 0.205078125)
    _close("=HYPGEOM.DIST(1.9,4,8,20,FALSE)",
           0.363261093911249)
    assert _value("=BINOM.DIST(11,10,0.5,FALSE)") == "#NUM!"
    assert _value("=BINOM.DIST(-1,10,0.5,TRUE)") == "#NUM!"
    assert _value("=BINOM.DIST.RANGE(10,0.5,6,3)") == "#NUM!"
    assert _value("=POISSON.DIST(-1,5,TRUE)") == "#NUM!"
    assert _value("=HYPGEOM.DIST(5,4,8,20,FALSE)") == "#NUM!"
    # Excel #NUM! where LibreOffice answers 0 (verified).
    assert _value("=NEGBINOM.DIST(10,5,1,FALSE)") == "#NUM!"


def test_continuous_families():
    _close("=EXPON.DIST(0.2,10,TRUE)", 0.864664716763387)
    _close("=EXPON.DIST(0.2,10,FALSE)", 1.35335283236613)
    _close("=EXPONDIST(0.2,10,TRUE)", 0.864664716763387)
    _close("=GAMMA.DIST(10,9,2,TRUE)", 0.0680936347218484)
    _close("=GAMMA.DIST(10,9,2,FALSE)", 0.0326390196740794)
    _close("=GAMMA.INV(0.068094,9,2)", 10.0000111914372)
    _close("=GAMMADIST(10,9,2,TRUE)", 0.0680936347218484)
    _close("=GAMMAINV(0.068094,9,2)", 10.0000111914372)
    _close("=GAMMALN(4)", 1.79175946922806)
    _close("=GAMMALN.PRECISE(4)", 1.79175946922806)
    _close("=GAMMA(2.5)", 1.32934038817914)
    _close("=GAMMA(-0.5)", -3.54490770181103)
    assert _value("=GAMMA(5)") == 24 or \
        math.isclose(_value("=GAMMA(5)"), 24)
    _close("=BETA.DIST(0.5,8,10,TRUE)", 0.685470581054688)
    _close("=BETA.DIST(0.5,8,10,FALSE)", 2.967529296875)
    _close("=BETA.DIST(2,8,10,TRUE,1,3)", 0.685470581054688)
    _close("=BETA.INV(0.68547,8,10)", 0.499999804195881)
    _close("=BETA.INV(0.68547,8,10,1,3)", 1.99999960839176)
    _close("=BETADIST(0.5,8,10)", 0.685470581054688)
    _close("=BETAINV(0.68547,8,10)", 0.499999804195881)
    assert _value("=BETA.INV(0,8,10)") == 0
    assert _value("=BETA.INV(1,8,10,1,3)") == 3
    _close("=WEIBULL.DIST(105,20,100,TRUE)",
           0.929581390069277)
    _close("=WEIBULL.DIST(105,20,100,FALSE)",
           0.0355888640245043)
    _close("=WEIBULL(105,20,100,TRUE)", 0.929581390069277)
    assert _value("=EXPON.DIST(-1,10,TRUE)") == "#NUM!"
    assert _value("=GAMMA.DIST(10,0,2,TRUE)") == "#NUM!"
    assert _value("=BETA.DIST(1.5,8,10,TRUE)") == "#NUM!"
    assert _value("=WEIBULL.DIST(-1,20,100,TRUE)") == "#NUM!"
    assert _value("=GAMMA(0)") == "#NUM!"
    assert _value("=GAMMA(-1)") == "#NUM!"
    assert _value("=GAMMALN(-1)") == "#NUM!"


def test_confidence_tests_prob():
    _close("=CONFIDENCE.NORM(0.05,2.5,50)",
           0.692951912174839)
    _close("=CONFIDENCE(0.05,2.5,50)", 0.692951912174839)
    _close("=CONFIDENCE.T(0.05,2.5,50)", 0.710492138739324)
    assert _value("=CONFIDENCE.NORM(0,2.5,50)") == "#NUM!"
    assert _value("=CONFIDENCE.NORM(0.05,0,50)") == "#NUM!"
    _close("=Z.TEST(A1:A5,3)", 0.5)
    _close("=Z.TEST(A1:A5,2)", 0.0786496035251426)
    _close("=ZTEST(A1:A5,3)", 0.5)
    _close("=T.TEST(A1:A5,B1:B5,2,1)", 0.0248961634602227)
    _close("=T.TEST(A1:A5,B1:B5,2,2)", 0.229846929774328)
    _close("=T.TEST(A1:A5,B1:B5,1,3)", 0.115255510693972)
    _close("=TTEST(A1:A5,B1:B5,2,2)", 0.229846929774328)
    _close("=CHISQ.TEST(A1:A5,C1:C5)", 2.55415463086148e-25)
    _close("=CHITEST(A1:A5,C1:C5)", 2.55415463086148e-25)
    _close("=F.TEST(A1:A5,B1:B5)", 0.794415515191275)
    _close("=FTEST(A1:A5,B1:B5)", 0.794415515191275)
    _close("=PROB(A1:A5,D1:D5,2,4)", 0.75)
    _close("=PROB(A1:A5,D1:D5,2)", 0.2)
    assert _value("=T.TEST(A1:A5,B1:B5,3,2)") == "#NUM!"
    assert _value("=T.TEST(A1:A5,B1:B5,2,4)") == "#NUM!"
    assert _value("=CHISQ.TEST(A1:A5,C1:C4)") == "#N/A"
    assert _value("=PROB(A1:A5,D1:D4,2)") == "#N/A"


def test_erf_dollar_fixed():
    _close("=ERF(0.745)", 0.707928920095738)
    _close("=ERF(0,0.745)", 0.707928920095738)
    _close("=ERF(1,0)", -0.842700792949715)
    _close("=ERF(-1)", -0.842700792949715)
    _close("=ERFC(0.745)", 0.292071079904262)
    assert _value("=ERFC(0)") == 1
    _close("=ERF.PRECISE(0.745)", 0.707928920095738)
    _close("=ERFC.PRECISE(0.745)", 0.292071079904262)
    assert _value("=DOLLAR(1234.567)") == "$1,234.57"
    assert _value("=DOLLAR(1234.567,-2)") == "$1,200"
    assert _value("=DOLLAR(-1234.567,2)") == "-$1,234.57"
    assert _value("=DOLLAR(0)") == "$0.00"
    assert _value("=DOLLAR(-0.001,2)") == "$0.00"
    assert _value("=DOLLAR(1234567.891,2)") == "$1,234,567.89"
    assert _value("=FIXED(1234.567,1)") == "1,234.6"
    assert _value("=FIXED(1234.567,1,TRUE)") == "1234.6"
    assert _value("=FIXED(-1234.567,2)") == "-1,234.57"
    assert _value("=FIXED(44.332,1)") == "44.3"
    assert _value("=FIXED(1234.567,-1)") == "1,230"
    assert _value("=FIXED(0.005,2)") == "0.01"
    assert _value("=FIXED(1234.567,10)") == "1,234.5670000000"


# ------------------------------------------------ file spelling
def _file_wb():
    return _book([
        "=NORM.S.DIST(1,TRUE)", "=NORM.INV(0.975,40,1.5)",
        "=T.DIST.2T(1.5,10)", "=CHISQ.INV.RT(0.05,5)",
        "=F.DIST(2,5,10,TRUE)", "=F.INV(0.95,5,10)",
        "=BINOM.DIST(6,10,0.5,TRUE)",
        "=BINOM.DIST.RANGE(10,0.5,3,6)",
        "=POISSON.DIST(2,5,TRUE)",
        "=GAMMA.INV(0.068094,9,2)",
        "=BETA.DIST(0.5,8,10,TRUE)",
        "=WEIBULL.DIST(105,20,100,TRUE)",
        "=HYPGEOM.DIST(1,4,8,20,TRUE)",
        "=NEGBINOM.DIST(10,5,0.25,TRUE)",
        "=CONFIDENCE.T(0.05,2.5,50)",
        "=ERF.PRECISE(0.745)", "=GAMMA(2.5)",
        "=DOLLAR(1234.567)", "=FIXED(1234.567,1)",
        "=NORMSDIST(1)", "=TDIST(1.5,10,2)",
        "=CHIDIST(10,5)", "=FDIST(2,5,10)",
        "=FINV(0.05,5,10)", "=CHITEST(A1:A5,C1:C5)",
        "=T.TEST(A1:A5,B1:B5,2,2)", "=Z.TEST(A1:A5,2)",
        "=PROB(A1:A5,D1:D5,2,4)",
        "=LOGNORM.DIST(4,3.5,1.2,TRUE)",
        "=EXPON.DIST(0.2,10,TRUE)"])


def _close_cell(result, expected):
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (result, expected)


def test_xlsx_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_xlsx,
        import_xlsx,
    )
    data = export_xlsx(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        text = "".join(
            archive.read(name).decode("utf-8", "ignore")
            for name in archive.namelist()
            if name.endswith(".xml"))
    # Modern spellings ride _xlfn. (verified: bare they
    # read #NAME? in LibreOffice); legacy, DOLLAR/FIXED
    # and PROB ride bare and calculate there.
    for spelled in ("_xlfn.NORM.S.DIST(", "_xlfn.T.DIST.2T(",
                    "_xlfn.F.DIST(", "_xlfn.BINOM.DIST.RANGE(",
                    "_xlfn.GAMMA(", "_xlfn.ERF.PRECISE(",
                    "_xlfn.T.TEST(", "DOLLAR(", "FIXED(",
                    "NORMSDIST(", "TDIST(", "FDIST(",
                    "FINV(", "CHITEST(", "PROB("):
        assert spelled in text, spelled
    assert "_xlfn.DOLLAR" not in text
    assert "_xlfn.TDIST" not in text
    values = evaluate_workbook(import_xlsx(data))[0]
    _close_cell(values["K1"], 0.841344746068543)
    _close_cell(values["K5"], 0.835805049100261)
    _close_cell(values["K6"], 3.32583453041301)
    _close_cell(values["K8"], 0.7734375)
    assert values["K18"] == "$1,234.57"
    _close_cell(values["K23"], 0.164194950899739)
    _close_cell(values["K24"], 3.32583453041301)
    _close_cell(values["K25"], 2.55415463086148e-25)


def test_ods_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_ods,
        import_ods,
    )
    data, _note = export_ods(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # ODS spellings verified by LibreOffice conversion:
    # modern under COM.MICROSOFT.*, BINOM.DIST.RANGE and
    # GAMMA native bare, legacy ambiguous under LEGACY.*.
    for spelled in ("COM.MICROSOFT.NORM.S.DIST(",
                    "COM.MICROSOFT.F.DIST(",
                    "COM.MICROSOFT.F.INV(",
                    "COM.MICROSOFT.ERF.PRECISE(",
                    "BINOM.DIST.RANGE(", "GAMMA(",
                    "LEGACY.NORMSDIST(", "LEGACY.TDIST(",
                    "LEGACY.CHIDIST(", "LEGACY.FDIST(",
                    "LEGACY.FINV(", "LEGACY.CHITEST(",
                    "DOLLAR(", "PROB("):
        assert spelled in content, spelled
    assert "COM.MICROSOFT.BINOM.DIST.RANGE" not in content
    assert "COM.MICROSOFT.GAMMA(" not in content
    values = evaluate_workbook(import_ods(data))[0]
    _close_cell(values["K1"], 0.841344746068543)
    _close_cell(values["K5"], 0.835805049100261)
    _close_cell(values["K6"], 3.32583453041301)
    _close_cell(values["K8"], 0.7734375)
    _close_cell(values["K23"], 0.164194950899739)
    _close_cell(values["K24"], 3.32583453041301)


def test_ods_import_libreoffice_spellings():
    # LibreOffice writes F.DIST as native FDIST(x;…;TRUE)
    # and F.INV as FINV(p;…) in ODS, legacy under
    # LEGACY.* — import must read each with its own tail.
    from backend.document import odf_formula_to_excel as _odf_formula
    assert _odf_formula("of:=FDIST(2;5;10;TRUE())") == \
        "=F.DIST(2,5,10,TRUE())"
    assert _odf_formula("of:=FINV(0.95;5;10)") == \
        "=F.INV(0.95,5,10)"
    assert _odf_formula("of:=LEGACY.FDIST(2;5;10)") == \
        "=FDIST(2,5,10)"
    assert _odf_formula("of:=LEGACY.FINV(0.05;5;10)") == \
        "=FINV(0.05,5,10)"
    assert _odf_formula("of:=LEGACY.CHIDIST(10;5)") == \
        "=CHIDIST(10,5)"


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("NORM.DIST", "T.TEST", "GAMMA", "ERF",
                 "DOLLAR", "FIXED", "PROB", "BINOM.DIST",
                 "NORMSDIST", "FDIST"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Gamma(5)", "=Dollar(5)"])
    wb["names"] = [
        {"name": "Gamma", "ref": "LAMBDA(n,n+1000)"},
        {"name": "Dollar", "ref": "LAMBDA(n,n+2000)"}]
    # As with the P36-P40 families, an existing defined
    # name keeps its meaning over the new function.
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


# ------------------------------------------------------- JS mirror
def test_js_mirror_p41_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=NORM.S.DIST(1,TRUE)", "=NORM.DIST(42,40,1.5,FALSE)",
        "=NORM.S.INV(0.975)", "=LOGNORM.DIST(4,3.5,1.2,TRUE)",
        "=T.DIST(1.5,10,TRUE)", "=T.DIST.2T(1.5,10)",
        "=T.INV.2T(0.05,10)", "=CHISQ.DIST(10,5,TRUE)",
        "=CHISQ.INV.RT(0.05,5)", "=F.DIST(2,5,10,TRUE)",
        "=F.INV(0.95,5,10)", "=BINOM.DIST(6,10,0.5,TRUE)",
        "=BINOM.DIST.RANGE(10,0.5,3,6)",
        "=BINOM.INV(10,0.5,0.75)", "=POISSON.DIST(2,5,TRUE)",
        "=EXPON.DIST(0.2,10,TRUE)",
        "=GAMMA.DIST(10,9,2,TRUE)",
        "=GAMMA.INV(0.068094,9,2)", "=GAMMALN(4)",
        "=GAMMA(-0.5)", "=BETA.DIST(0.5,8,10,TRUE)",
        "=BETA.INV(0.68547,8,10,1,3)",
        "=WEIBULL.DIST(105,20,100,TRUE)",
        "=HYPGEOM.DIST(1,4,8,20,TRUE)",
        "=NEGBINOM.DIST(10,5,0.25,TRUE)",
        "=CONFIDENCE.NORM(0.05,2.5,50)",
        "=CONFIDENCE.T(0.05,2.5,50)", "=ERF(0.745)",
        "=ERFC.PRECISE(0.745)", "=DOLLAR(1234.567)",
        "=FIXED(1234.567,1,TRUE)", "=NORMSDIST(1)",
        "=TDIST(1.5,10,2)", "=FDIST(2,5,10)",
        "=FINV(0.05,5,10)", "=Z.TEST(A1:A5,2)",
        "=T.TEST(A1:A5,B1:B5,2,1)",
        "=CHISQ.TEST(A1:A5,C1:C5)", "=F.TEST(A1:A5,B1:B5)",
        "=PROB(A1:A5,D1:D5,2,4)", "=NORM.S.INV(0)",
        "=LOGNORM.DIST(0,3.5,1.2,TRUE)",
        "=NEGBINOM.DIST(10,5,1,FALSE)"]
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(_book(formulas))],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        0.841344746068543, 0.109340049783996, 1.95996398454005,
        0.0390835557068005, 0.91774633677728,
        0.16450732644544, 2.22813885198628, 0.924764753853488,
        11.0704976935164, 0.835805049100261, 3.32583453041301,
        0.828125, 0.7734375, 6, 0.124652019483081,
        0.864664716763387, 0.0680936347218484,
        10.0000111914372, 1.79175946922806, -3.54490770181103,
        0.685470581054688, 1.99999960839176, 0.929581390069277,
        0.465428276573787, 0.313514058478177, 0.692951912174839,
        0.710492138739324, 0.707928920095738,
        0.292071079904262, "$1,234.57", "1234.6",
        0.841344746068543, 0.16450732644544, 0.164194950899739,
        3.32583453041301, 0.0786496035251426,
        0.0248961634602227, 2.55415463086148e-25,
        0.794415515191275, 0.75, "#NUM!", "#NUM!", "#NUM!"]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
