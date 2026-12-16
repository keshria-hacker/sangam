"""P37-OFFICE: the recorded spreadsheet leftovers close.

Dotted modern spellings (STDEV.S … CEILING.MATH,
NETWORKDAYS.INTL), YEARFRAC all bases, TEXTSPLIT,
REGEXTEST/REGEXEXTRACT/REGEXREPLACE on a bounded Pike-VM
engine (a user pattern can never hang the grid — ReDoS
shapes answer in linear time), and RAND/RANDBETWEEN with
honest volatile semantics: a fresh draw every
recalculation, stable within one pass where a cell is
read twice, never a faked fixed value.

File spelling verified against LibreOffice 24.2.7.2:
XLSX ``_xlfn.`` for the dotted/TEXTSPLIT/REGEX/.INTL
family (bare reads #NAME? there), ODS ``COM.MICROSOFT.``
for the dotted statistics/math family (LibreOffice
calculates those), ``_xlfn.`` preserved in ODS for
TEXTSPLIT/REGEX*/.INTL/ISO.CEILING which LibreOffice
cannot calculate yet (named in the export note),
YEARFRAC/RAND/RANDBETWEEN bare both ways. Where Excel
and LibreOffice differ on error codes (PERCENTILE.EXC
outside the data, YEARFRAC basis 5, MODE.MULT with no
repeat) Excel wins: #NUM! / #NUM! / #N/A.
"""
from __future__ import annotations

import io
import json
import math
import os
import subprocess
import sys
import time
import zipfile
from datetime import date
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _cells():
    return {"B1": {"v": "1"}, "B2": {"v": "2"},
            "B3": {"v": "3"}, "B4": {"v": "4"},
            "B5": {"v": "4"}, "B6": {"v": "4"},
            "C1": {"v": "10"}, "C2": {"v": "20"},
            "D1": {"v": "apple"}, "D2": {"v": "Banana"}}


def _book(formulas, extra=None):
    cells = _cells()
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"E{i}"] = {"v": formula}
    return {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells}]}


def _value(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book([formula]))[0].get("E1")


def _values(formula):
    from backend.spreadsheet import evaluate_workbook
    return evaluate_workbook(_book([formula]))[0]


def _close(formula, expected):
    result = _value(formula)
    assert isinstance(result, (int, float)) \
        and not isinstance(result, bool), (formula, result)
    assert math.isclose(result, expected, rel_tol=1e-12), \
        (formula, result, expected)


# ------------------------------------------------ dotted family
def test_dotted_statistics_alias_the_classics():
    _close("=STDEV.S(B1:B5)", 1.3038404810405297)
    _close("=STDEV.P(B1:B5)", 1.16619037896906)
    _close("=VAR.S(B1:B5)", 1.7)
    _close("=VAR.P(B1:B5)", 1.36)
    assert _value("=MODE.SNGL(B1:B5)") == 4
    assert _value("=MODE.SNGL(B1:B4)") == "#N/A"
    assert _value("=RANK.EQ(3,B1:B5)") == 3
    assert _value("=RANK.EQ(4,B1:B5,1)") == 4
    _close("=PERCENTILE.INC(B1:B5,0.5)", 3)
    _close("=QUARTILE.INC(B1:B5,1)", 2)
    # Imported spellings evaluate too.
    _close("=_xlfn.STDEV.S(B1:B5)", 1.3038404810405297)
    _close("=COM.MICROSOFT.STDEV.S(B1:B5)",
           1.3038404810405297)


def test_exclusive_percentile_and_quartile():
    _close("=PERCENTILE.EXC(B1:B5,0.5)", 3)
    _close("=QUARTILE.EXC(B1:B5,1)", 1.5)
    _close("=QUARTILE.EXC(B1:B5,3)", 4)
    # Outside the data is #NUM! (Excel), never clamped;
    # LibreOffice reads #VALUE! here — Excel wins.
    assert _value("=PERCENTILE.EXC(B1:B5,0)") == "#NUM!"
    assert _value("=PERCENTILE.EXC(B1:B5,1)") == "#NUM!"
    assert _value("=PERCENTILE.EXC(B1:B5,0.1)") == "#NUM!"
    assert _value("=QUARTILE.EXC(B1:B5,0)") == "#NUM!"
    assert _value("=QUARTILE.EXC(B1:B5,4)") == "#NUM!"


def test_rank_avg_and_mode_mult():
    assert _value("=RANK.AVG(4,B1:B5)") == 1.5
    assert _value("=RANK.AVG(4,B1:B5,1)") == 4.5
    assert _value("=RANK.AVG(3,B1:B5)") == 3
    # MODE.MULT spills down, first-seen order.
    values = _values("=MODE.MULT(B1:B6)")
    assert values["E1"] == 4
    values = _values("=MODE.MULT(1,2,2,3,3)")
    assert [values["E1"], values["E2"]] == [2, 3]
    assert _value("=MODE.MULT(B1:B4)") == "#N/A"
    assert _value("=SUM(MODE.MULT(1,2,2,3,3))") == 5


def test_ceiling_floor_math_precise_iso():
    # Verified in LibreOffice: .MATH rounds toward
    # +infinity/-infinity; mode flips negatives.
    assert _value("=CEILING.MATH(-4.2)") == -4
    assert _value("=CEILING.MATH(-4.2,1,-1)") == -5
    assert _value("=FLOOR.MATH(-4.2)") == -5
    assert _value("=FLOOR.MATH(-4.2,1,-1)") == -4
    assert _value("=CEILING.MATH(4.2,-1)") == 5
    assert _value("=CEILING.MATH(4.2,0)") == 0
    assert _value("=CEILING.MATH(4.2,2)") == 6
    assert _value("=FLOOR.MATH(4.8,2)") == 4
    assert _value("=CEILING.PRECISE(-4.2,1)") == -4
    assert _value("=FLOOR.PRECISE(-4.2,1)") == -5
    assert _value("=ISO.CEILING(-4.2,1)") == -4
    assert _value("=ISO.CEILING(4.2)") == 5


def test_workday_intl_weekend_codes_and_strings():
    # 2023-01-02 is a Monday; that week has 5 workdays
    # under a Saturday/Sunday weekend, 6 under Sunday-only.
    assert _value(
        "=NETWORKDAYS.INTL(DATE(2023,1,2),"
        "DATE(2023,1,8),1)") == 5
    assert _value(
        '=NETWORKDAYS.INTL(DATE(2023,1,2),'
        'DATE(2023,1,8),"0000011")') == 5
    assert _value(
        "=NETWORKDAYS.INTL(DATE(2023,1,2),"
        "DATE(2023,1,8),11)") == 6
    assert _value(
        "=NETWORKDAYS.INTL(DATE(2023,1,8),"
        "DATE(2023,1,2),1)") == -5
    assert _value(
        '=NETWORKDAYS.INTL(DATE(2023,1,2),'
        'DATE(2023,1,8),"1111111")') == 0
    assert _value(
        "=NETWORKDAYS.INTL(DATE(2023,1,2),"
        "DATE(2023,1,8),9)") == "#VALUE!"
    assert _value(
        "=WORKDAY.INTL(DATE(2023,1,6),1,1)") \
        == date(2023, 1, 9)
    assert _value(
        '=WORKDAY.INTL(DATE(2023,1,6),1,"0000011")') \
        == date(2023, 1, 9)
    # Friday/Saturday weekend (code 7): Friday +1 workday
    # is Sunday.
    assert _value(
        "=WORKDAY.INTL(DATE(2023,1,6),1,7)") \
        == date(2023, 1, 8)
    assert _value(
        '=WORKDAY.INTL(DATE(2023,1,6),1,"1111111")') \
        == "#VALUE!"
    assert _value(
        "=WORKDAY.INTL(DATE(2023,1,7),0,1)") \
        == date(2023, 1, 7)


# ------------------------------------------------------- YEARFRAC
def test_yearfrac_all_bases_libreoffice_values():
    # Every expected value below was read back from a
    # real LibreOffice 24.2.7.2 conversion.
    _close("=YEARFRAC(DATE(2023,1,31),DATE(2023,2,28),0)",
           0.0777777777777778)
    _close("=YEARFRAC(DATE(2023,2,28),DATE(2023,8,31),0)",
           0.502777777777778)
    _close("=YEARFRAC(DATE(2024,2,29),DATE(2024,8,29),0)",
           0.497222222222222)
    _close("=YEARFRAC(DATE(2023,2,28),DATE(2023,3,31),0)",
           31 / 360)
    _close("=YEARFRAC(DATE(2023,2,28),DATE(2024,2,29),0)",
           1)
    _close("=YEARFRAC(DATE(2023,1,30),DATE(2023,1,31),0)",
           0)
    _close("=YEARFRAC(DATE(2023,1,1),DATE(2024,1,1),1)", 1)
    _close("=YEARFRAC(DATE(2023,6,15),DATE(2024,6,15),1)",
           1)
    _close("=YEARFRAC(DATE(2023,1,1),DATE(2025,1,1),1)",
           2.00091240875912)
    _close("=YEARFRAC(DATE(2024,1,15),DATE(2026,9,30),1)",
           2.70711678832117)
    _close("=YEARFRAC(DATE(2023,1,1),DATE(2023,7,1),2)",
           0.502777777777778)
    _close("=YEARFRAC(DATE(2023,1,1),DATE(2023,7,1),3)",
           0.495890410958904)
    _close("=YEARFRAC(DATE(2023,1,31),DATE(2023,2,28),4)",
           0.0777777777777778)
    _close("=YEARFRAC(DATE(2023,2,28),DATE(2023,3,31),4)",
           32 / 360)
    # Order does not matter; basis defaults to 0; a basis
    # outside 0-4 is #NUM! (Excel; LibreOffice #VALUE!).
    _close("=YEARFRAC(DATE(2023,7,30),DATE(2023,1,1))",
           0.580555555555556)
    assert _value(
        "=YEARFRAC(DATE(2023,1,1),DATE(2024,1,1),5)") \
        == "#NUM!"


# ------------------------------------------------------ TEXTSPLIT
def test_textsplit_spills_and_pads():
    values = _values('=TEXTSPLIT("a,b,c",",")')
    assert [values["E1"], values["F1"], values["G1"]] \
        == ["a", "b", "c"]
    values = _values('=TEXTSPLIT("a;b;c","",  ";")')
    assert [values["E1"], values["E2"], values["E3"]] \
        == ["a", "b", "c"]
    values = _values('=TEXTSPLIT("a,b;c",",",";")')
    assert [values["E1"], values["F1"],
            values["E2"], values["F2"]] \
        == ["a", "b", "c", "#N/A"]
    values = _values('=TEXTSPLIT("a,b;c",",",";",0,0,"-")')
    assert values["F2"] == "-"
    # ignore_empty drops the empty pieces.
    values = _values('=TEXTSPLIT("a,,b",",","",1)')
    assert [values["E1"], values["F1"]] == ["a", "b"]
    assert "G1" not in values
    # match_mode 1 ignores delimiter case.
    values = _values('=TEXTSPLIT("aXbxc","x","",0,1)')
    assert [values["E1"], values["F1"], values["G1"]] \
        == ["a", "b", "c"]
    # Several delimiters ride a range.
    values = _values(
        '=TEXTSPLIT("a,b;c",D1:D2)',
    )
    assert values["E1"] == "a,b;c"
    assert _value('=TEXTSPLIT("abc","")') == "#VALUE!"
    assert _value('=TEXTSPLIT("",",","",1)') == "#CALC!"
    assert _value('=INDEX(TEXTSPLIT("a,b",","),2)') == "b"


# --------------------------------------------------------- REGEX*
def test_regex_family():
    assert _value('=REGEXTEST("abc123","[0-9]+")') is True
    assert _value('=REGEXTEST("abc","[0-9]+")') is False
    assert _value('=REGEXTEST("ABC","abc",1)') is True
    assert _value('=REGEXTEST("ABC","abc",0)') is False
    assert _value('=REGEXTEST("ABC","abc",2)') == "#VALUE!"
    assert _value(
        '=REGEXEXTRACT("abc123","[0-9]+")') == "123"
    assert _value(
        '=REGEXEXTRACT("abc","[0-9]+")') == "#N/A"
    values = _values('=REGEXEXTRACT("a1 b22 c333",'
                     '"[0-9]+",1)')
    assert [values["E1"], values["F1"], values["G1"]] \
        == ["1", "22", "333"]
    values = _values(
        '=REGEXEXTRACT("2023-01-15",'
        '"(\\d+)-(\\d+)-(\\d+)",2)')
    assert [values["E1"], values["F1"], values["G1"]] \
        == ["2023", "01", "15"]
    assert _value(
        '=REGEXEXTRACT("abc","b",2)') == "#VALUE!"
    assert _value(
        '=REGEXREPLACE("abc123","[0-9]+","#")') == "abc#"
    assert _value(
        '=REGEXREPLACE("2023-01-15",'
        '"(\\d+)-(\\d+)-(\\d+)","$3/$2/$1")') \
        == "15/01/2023"
    assert _value(
        '=REGEXREPLACE("a1 b2","[0-9]","#",2)') == "a1 b#"
    assert _value(
        '=REGEXREPLACE("a1","[0-9]","$$&")') == "a$&"
    assert _value(
        '=REGEXREPLACE("abc","b","[$&]")') == "a[b]c"
    # Anchors, boundaries, classes, lazy quantifiers.
    assert _value('=REGEXTEST("hello","^h.*o$")') is True
    assert _value(
        '=REGEXEXTRACT("hi there","\\b\\w+")') == "hi"
    assert _value(
        '=REGEXEXTRACT("<a><b>","<.+?>")') == "<a>"
    assert _value(
        '=REGEXEXTRACT("aaa","a{2,3}")') == "aaa"
    assert _value('=REGEXTEST("a b","(?i)A B")') is True


def test_regex_is_bounded_and_refuses_unsafe_syntax():
    # Catastrophic-backtracking shapes answer at once on
    # the Pike VM; a backtracking engine would hang here.
    start = time.monotonic()
    assert _value(
        '=REGEXTEST(REPT("a",2000)&"b","(a+)+$")') is False
    assert _value(
        '=REGEXTEST(REPT("a",2000)&"b","(a|aa)+$")') \
        is False
    assert _value(
        '=REGEXTEST(REPT("a",2000)&"b","a*a*a*a*b")') \
        is True
    assert time.monotonic() - start < 10
    # Refused, never guessed: backreference, lookahead,
    # named group, possessive quantifier, bad pattern.
    for formula in ('=REGEXTEST("aa","(a)\\1")',
                    '=REGEXTEST("ab","a(?=b)")',
                    '=REGEXTEST("ab","(?<x>a)b")',
                    '=REGEXTEST("ab","a++b")',
                    '=REGEXTEST("ab","[a-")',
                    '=REGEXTEST("ab","a{3,2}")'):
        assert _value(formula) == "#VALUE!", formula


# ------------------------------------------------------------ RAND
def test_rand_volatile_semantics():
    from backend.spreadsheet import evaluate_workbook
    # Fresh draw per recalculation: many passes are not
    # all the same value (never faked determinism), and
    # every draw is in range.
    draws = [evaluate_workbook(_book(["=RAND()"]))[0]["E1"]
             for _ in range(20)]
    assert all(0 <= draw < 1 for draw in draws)
    assert len(set(draws)) > 1
    ints = [evaluate_workbook(
        _book(["=RANDBETWEEN(1,6)"]))[0]["E1"]
        for _ in range(50)]
    assert all(isinstance(n, int) and 1 <= n <= 6
               for n in ints)
    assert _value("=RANDBETWEEN(6,1)") == "#NUM!"
    assert _value("=RANDBETWEEN(5,5)") == 5
    assert _value("=RAND(1)") == "#VALUE!"
    # Within one pass, cells reading one RAND cell agree
    # (the cell cache), as in Excel.
    values = evaluate_workbook(_book(
        ["=RAND()", "=E1", "=E1=E2"]))[0]
    assert values["E1"] == values["E2"]
    assert values["E3"] is True


# ----------------------------------------------------------- files
def _file_wb():
    formulas = [
        "=STDEV.S(B1:B5)", "=CEILING.MATH(-4.2)",
        "=YEARFRAC(DATE(2023,1,1),DATE(2024,1,1),1)",
        "=NETWORKDAYS.INTL(DATE(2023,1,2),"
        "DATE(2023,1,8),1)",
        '=TEXTSPLIT("a,b",",")',
        '=REGEXTEST("abc123","[0-9]+")',
        '=REGEXEXTRACT("abc123","[0-9]+")',
        '=REGEXREPLACE("abc123","[0-9]+","#")',
        "=RAND()", "=RANDBETWEEN(1,6)",
        "=ISO.CEILING(-4.2)", "=MODE.SNGL(B1:B5)"]
    return _book(formulas)


def test_xlsx_spelling_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_xlsx,
        import_xlsx,
    )
    data = export_xlsx(_file_wb())
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        sheet = next(
            name for name in archive.namelist()
            if name.startswith("xl/worksheets"))
        text = archive.read(sheet).decode()
    for spelled in ("_xlfn.STDEV.S(", "_xlfn.CEILING.MATH(",
                    "_xlfn.NETWORKDAYS.INTL(",
                    "_xlfn.TEXTSPLIT(", "_xlfn.REGEXTEST(",
                    "_xlfn.REGEXEXTRACT(",
                    "_xlfn.REGEXREPLACE(",
                    "_xlfn.ISO.CEILING(", "_xlfn.MODE.SNGL(",
                    "YEARFRAC(", "RAND()", "RANDBETWEEN("):
        assert spelled in text, spelled
    assert "_xlfn.YEARFRAC" not in text
    assert "_xlfn.RAND" not in text
    back = import_xlsx(data)
    values = evaluate_workbook(back)[0]
    _close_values = values["E1"]
    assert math.isclose(_close_values, 1.3038404810405297)
    assert values["E2"] == -4
    assert values["E3"] == 1
    assert values["E4"] == 5
    assert values["E5"] == "a"
    assert values["E6"] is True
    assert values["E7"] == "123"
    assert values["E8"] == "abc#"
    assert 0 <= values["E9"] < 1
    assert 1 <= values["E10"] <= 6
    assert values["E11"] == -4
    assert values["E12"] == 4


def test_ods_spelling_note_and_round_trip():
    from backend.spreadsheet import (
        evaluate_workbook,
        export_notes,
        export_ods,
        import_ods,
    )
    wb = _file_wb()
    data, _note = export_ods(wb)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        content = archive.read("content.xml").decode()
    # LibreOffice's own spellings, verified: the dotted
    # family, the .INTL pair and ISO.CEILING ride
    # COM.MICROSOFT. and calculate there;
    # TEXTSPLIT/REGEX ride _xlfn. preserved (LibreOffice
    # cannot calculate them yet — and bare REGEXTEST
    # would answer a position there, not TRUE/FALSE);
    # YEARFRAC/RAND ride bare.
    for spelled in ("COM.MICROSOFT.STDEV.S(",
                    "COM.MICROSOFT.CEILING.MATH(",
                    "COM.MICROSOFT.MODE.SNGL(",
                    "_xlfn.TEXTSPLIT(", "_xlfn.REGEXTEST(",
                    "COM.MICROSOFT.NETWORKDAYS.INTL(",
                    "COM.MICROSOFT.ISO.CEILING(",
                    "YEARFRAC(", "RAND()"):
        assert spelled in content, spelled
    notes = export_notes(wb, "ods")
    assert any("TEXTSPLIT" in note and "REGEXTEST" in note
               and "#NAME?" in note for note in notes), notes
    assert not any("NETWORKDAYS.INTL" in note
                   for note in notes), notes
    back = import_ods(data)
    values = evaluate_workbook(back)[0]
    assert math.isclose(values["E1"], 1.3038404810405297)
    assert values["E4"] == 5
    assert values["E6"] is True
    assert values["E12"] == 4


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("STDEV.S", "YEARFRAC", "TEXTSPLIT",
                 "REGEXTEST", "RAND"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$B$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    from backend.spreadsheet import evaluate_workbook
    wb = _book(["=Rand(5)", "=LET(textsplit,"
                "LAMBDA(x,x*2),textsplit(21))"])
    wb["names"] = [{"name": "Rand",
                    "ref": "LAMBDA(n,n+1000)"}]
    values = evaluate_workbook(wb)[0]
    assert values["E1"] == 1005
    assert values["E2"] == 42


# ------------------------------------------------------- JS mirror
def test_js_mirror_p37_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        "=STDEV.S(B1:B5)", "=STDEV.P(B1:B5)",
        "=VAR.S(B1:B5)", "=MODE.SNGL(B1:B5)",
        "=RANK.AVG(4,B1:B5)", "=PERCENTILE.EXC(B1:B5,0.5)",
        "=QUARTILE.EXC(B1:B5,1)", "=CEILING.MATH(-4.2)",
        "=CEILING.MATH(-4.2,1,-1)", "=FLOOR.MATH(-4.2,1,-1)",
        "=ISO.CEILING(-4.2)",
        "=YEARFRAC(DATE(2023,2,28),DATE(2023,8,31),0)",
        "=YEARFRAC(DATE(2023,1,1),DATE(2025,1,1),1)",
        "=YEARFRAC(DATE(2023,2,28),DATE(2023,3,31),4)",
        "=NETWORKDAYS.INTL(DATE(2023,1,2),DATE(2023,1,8),1)",
        "=WORKDAY.INTL(DATE(2023,1,6),1,7)",
        '=REGEXTEST("abc123","[0-9]+")',
        '=REGEXEXTRACT("a1 b22","[0-9]+",1)',
        '=REGEXREPLACE("2023-01-15",'
        '"(\\d+)-(\\d+)-(\\d+)","$3/$2/$1")',
        '=REGEXTEST(REPT("a",500)&"b","(a+)+$")',
        "=PERCENTILE.EXC(B1:B5,0)",
        '=REGEXTEST("aa","(a)\\1")']
    # Spilling formulas sit apart so their spill area is
    # empty (a blocked spill is #SPILL!, correctly).
    wb = _book(formulas, extra={
        "G1": {"v": '=TEXTSPLIT("a,b;c",",",";")'},
        "G4": {"v": "=MODE.MULT(1,2,2,3,3)"}})
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        1.3038404810405297, 1.16619037896906, 1.7, 4, 1.5,
        3, 1.5, -4, -5, -4, -4, 0.5027777777777778,
        2.0009124087591244, 32 / 360, 5,
        "2023-01-08T00:00:00.000Z", True, "1",
        "15/01/2023", False, "#NUM!", "#VALUE!"]
    for i, want in enumerate(expected, 1):
        got = values[f"E{i}"]
        if isinstance(want, float):
            assert math.isclose(got, want, rel_tol=1e-12), \
                (i, got, want)
        else:
            assert got == want, (i, got, want)
    # Spilled neighbours agree too.
    assert values["F18"] == "22"
    assert [values["G1"], values["H1"],
            values["G2"], values["H2"]] \
        == ["a", "b", "c", "#N/A"]
    assert [values["G4"], values["G5"]] == [2, 3]
