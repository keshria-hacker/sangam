"""P49-OFFICE: the DBCS/width text family recorded in P48.

LEFTB/RIGHTB/MIDB/LENB/FINDB/SEARCHB/REPLACEB, ASC and
JIS are pre-2007 and ride bare in XLSX and ODS (verified
calculating in LibreOffice 24.2.7.2). BAHTTEXT bare reads
#NAME? in LibreOffice; _xlfn. in XLSX and COM.MICROSOFT.
in ODS calculate there (verified). PHONETIC reads #NAME?
in LibreOffice in every spelling (verified); Sangam
returns the cell text itself, which is Excel's answer
when no furigana reading is stored (Sangam stores none),
and the ODS export note names it. Eleven functions in
both engines (KNOWN_FUNCTIONS 477 -> 488).

The byte width is LibreOffice's own table, extracted
whole-BMP by probe: width 2 exactly on 1100-11FF,
2E80-2FDF, 2FF0-31EF, 3200-4DBF, 4E00-A4CF,
AC00-D7AF, E000-FAFF, FE30-FE4F, FF00-FFEF; astral
characters count 4. CELL/INFO stay #NAME? (P48 record).
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _book(formulas, extra=None, names=None):
    cells = {
        "A1": {"v": "hello"}, "A2": {"v": "東京"},
        "A3": {"v": "5"},
    }
    if extra:
        cells.update(extra)
    for i, formula in enumerate(formulas, 1):
        cells[f"K{i}"] = {"v": formula}
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Data", "cells": cells},
        {"name": "Second", "cells": {"A1": {"v": "99"}}}]}
    if names:
        wb["names"] = names
    return wb


def _values(formulas, **kwargs):
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(_book(formulas, **kwargs))[0]
    return [values.get(f"K{i}")
            for i in range(1, len(formulas) + 1)]


def _value(formula, **kwargs):
    return _values([formula], **kwargs)[0]


# ------------------------------------------------------------- byte family
def test_lenb_counts_double_byte_characters():
    # All verified against LibreOffice 24.2.7.2.
    assert _value('=LENB("hello")') == 5
    assert _value('=LENB("あいう")') == 6
    assert _value('=LENB("aあb")') == 4
    assert _value('=LENB("ｱ")') == 2
    assert _value('=LENB("Ａ")') == 2
    assert _value('=LENB("한")') == 2
    assert _value('=LENB("क")') == 1
    assert _value('=LENB("कि")') == 2
    assert _value('=LENB("₹")') == 1
    assert _value('=LENB("α")') == 1
    assert _value('=LENB("😀")') == 4
    assert _value('=LENB("")') == 0
    assert _value("=LENB(123)") == 3
    assert _value("=LENB(A1)") == 5
    for formula in ("=LENB()", '=LENB("a","b")'):
        assert _value(formula) == "#VALUE!", formula


def test_leftb_rightb_midb_split_wide_characters():
    # A half-included wide character reads as a space
    # (verified).
    assert _value('=LEFTB("hello",2)') == "he"
    assert _value('=LEFTB("hello")') == "h"
    assert _value('=LEFTB("あいう",2)') == "あ"
    assert _value('=LEFTB("あいう",3)') == "あ "
    assert _value('=LEFTB("あいう",4)') == "あい"
    assert _value('=LEFTB("aあb",2)') == "a "
    assert _value('=LEFTB("aあb",3)') == "aあ"
    assert _value('=RIGHTB("hello",2)') == "lo"
    assert _value('=RIGHTB("あいう",2)') == "う"
    assert _value('=RIGHTB("あいう",3)') == " う"
    assert _value('=RIGHTB("hello",10)') == "hello"
    assert _value('=MIDB("hello",2,3)') == "ell"
    assert _value('=MIDB("あいう",3,2)') == "い"
    assert _value('=MIDB("あいう",2,2)') == "  "
    assert _value('=MIDB("あいう",1,3)') == "あ "
    assert _value('=MIDB("hello",10,2)') == ""
    assert _value('=LEFTB("hello",0)') == ""
    assert _value('=LEFTB("hello",2.9)') == "he"
    assert _value("=LEFTB(12345,2)") == "12"
    for formula in ('=LEFTB("hello",-1)',
                    '=RIGHTB("hello",-1)',
                    '=MIDB("hello",0,2)',
                    '=MIDB("hello",2,-1)',
                    '=LEFTB("hello",1,2)'):
        assert _value(formula) == "#VALUE!", formula


def test_findb_searchb_answer_byte_positions():
    assert _value('=FINDB("l","hello")') == 3
    assert _value('=FINDB("l","hello",4)') == 4
    assert _value('=FINDB("い","あいう")') == 3
    assert _value('=SEARCHB("L","hello")') == 3
    assert _value('=SEARCHB("い","あいう")') == 3
    assert _value('=SEARCHB("l?","hello")') == 3
    assert _value('=SEARCHB("h*o","hello")') == 1
    assert _value('=SEARCHB("~*","a*b")') == 2
    # A start inside the match's first character misses
    # it (verified).
    assert _value('=FINDB("い","あいう",4)') == "#VALUE!"
    assert _value('=SEARCHB("い","あいう",3)') == 3
    for formula in ('=FINDB("z","hello")',
                    '=SEARCHB("z","hello")',
                    '=FINDB("l","hello",0)',
                    '=FINDB("l","hello",10)'):
        assert _value(formula) == "#VALUE!", formula


def test_replaceb_replaces_bytes():
    assert _value('=REPLACEB("hello",2,3,"X")') == "hXo"
    assert _value('=REPLACEB("あいう",3,2,"X")') == "あXう"
    # Halves left behind read as spaces (verified).
    assert _value('=REPLACEB("あいう",2,2,"X")') == " X う"
    assert _value('=REPLACEB("hello",2,0,"X")') == "hXello"
    assert _value('=REPLACEB("hello",2.9,1,"X")') == "hXllo"
    for formula in ('=REPLACEB("hello",0,2,"X")',
                    '=REPLACEB("hello",2,-1,"X")',
                    '=REPLACEB("hello",2,1)'):
        assert _value(formula) == "#VALUE!", formula


# ----------------------------------------------------------------- ASC/JIS
def test_asc_narrows_full_width():
    assert _value('=ASC("ＡＢＣ１２３")') == "ABC123"
    assert _value('=ASC("アイウ")') == "ｱｲｳ"
    assert _value('=ASC("ｱｲｳ")') == "ｱｲｳ"
    assert _value('=ASC("ガ")') == "ｶﾞ"
    assert _value('=ASC("パピプ")') == "ﾊﾟﾋﾟﾌﾟ"
    assert _value('=ASC("ヴ")') == "ｳﾞ"
    assert _value('=ASC("ヷヸヹヺ")') == "ﾜﾞヰﾞヱﾞｦﾞ"
    # No half-width form exists: left as they are
    # (verified).
    assert _value('=ASC("ヰヱヲン")') == "ヰヱｦﾝ"
    assert _value('=ASC("ヶヵ")') == "ヶヵ"
    assert _value('=ASC("｡｢｣､･")') == "｡｢｣､･"
    assert _value('=ASC("ー・")') == "ｰ･"
    assert _value('=ASC("～")') == "~"
    assert _value('=ASC("＼")') == "\\"
    assert _value('=ASC("￥")') == "\\"
    assert _value('=ASC("hello")') == "hello"
    assert _value("=ASC(123)") == "123"
    assert _value('=ASC("")') == ""
    assert _value("=ASC()") == "#VALUE!"


def test_jis_widens_half_width():
    assert _value('=JIS("ABC123")') == "ＡＢＣ１２３"
    assert _value('=JIS("ｱｲｳ")') == "アイウ"
    assert _value('=JIS("アイウ")') == "アイウ"
    assert _value('=JIS("ｶﾞ")') == "ガ"
    assert _value('=JIS("ﾊﾟ")') == "パ"
    # ウ + ﾞ does not compose to ヴ (verified).
    assert _value('=JIS("ｳﾞ")') == "ウ゛"
    assert _value('=JIS("ﾞ")') == "゛"
    assert _value('=JIS("ﾟ")') == "゜"
    assert _value('=JIS("｡｢｣､･")') == "。「」、・"
    assert _value('=JIS("ｰ･")') == "ー・"
    assert _value('=JIS("~")') == "～"
    assert _value('=JIS("\\")') == "￥"
    assert _value('=JIS(" ")') == " "
    assert _value('=JIS("hello")') == "ｈｅｌｌｏ"
    assert _value("=JIS(123)") == "１２３"
    assert _value("=JIS()") == "#VALUE!"


# --------------------------------------------------------------- PHONETIC
def test_phonetic_returns_text_without_a_reading():
    # Sangam stores no furigana, so the text itself
    # comes back — Excel's answer for a cell with no
    # stored reading. A range reads its top-left cell.
    assert _value("=PHONETIC(A2)") == "東京"
    assert _value('=PHONETIC("漢字")') == "漢字"
    assert _value("=PHONETIC(A2:A3)") == "東京"
    assert _value("=PHONETIC(A1)") == "hello"
    assert _value("=PHONETIC(Z9)") == ""
    assert _value("=PHONETIC()") == "#VALUE!"
    assert _value("=PHONETIC(A1,A2)") == "#VALUE!"


# --------------------------------------------------------------- BAHTTEXT
def test_bahttext_thai_baht_words():
    # Verified against LibreOffice 24.2.7.2
    # (_xlfn.BAHTTEXT calculates there; bare #NAME?).
    cases = [
        (0, "ศูนย์บาทถ้วน"),
        (1, "หนึ่งบาทถ้วน"),
        (10, "สิบบาทถ้วน"),
        (11, "สิบเอ็ดบาทถ้วน"),
        (20, "ยี่สิบบาทถ้วน"),
        (21, "ยี่สิบเอ็ดบาทถ้วน"),
        (100, "หนึ่งร้อยบาทถ้วน"),
        (101, "หนึ่งร้อยหนึ่งบาทถ้วน"),
        (1001, "หนึ่งพันหนึ่งบาทถ้วน"),
        (1234, "หนึ่งพันสองร้อยสามสิบสี่บาทถ้วน"),
        (1000000, "หนึ่งล้านบาทถ้วน"),
        (1000001, "หนึ่งล้านหนึ่งบาทถ้วน"),
        (11000000, "สิบเอ็ดล้านบาทถ้วน"),
        (21000000, "ยี่สิบเอ็ดล้านบาทถ้วน"),
        (123456789,
         "หนึ่งร้อยยี่สิบสามล้านสี่แสนห้าหมื่นหกพัน"
         "เจ็ดร้อยแปดสิบเก้าบาทถ้วน"),
        (1000000000000, "หนึ่งล้านล้านบาทถ้วน"),
        (0.48, "สี่สิบแปดสตางค์"),
        (0.11, "สิบเอ็ดสตางค์"),
        (2.75, "สองบาทเจ็ดสิบห้าสตางค์"),
        (1.005, "หนึ่งบาทหนึ่งสตางค์"),
        (0.004, "ศูนย์บาทถ้วน"),
        (0.005, "หนึ่งสตางค์"),
        (-2.5, "ลบสองบาทห้าสิบสตางค์"),
        (-0.004, "ลบศูนย์บาทถ้วน"),
    ]
    for number, want in cases:
        got = _value(f"=BAHTTEXT({number})")
        assert got == want, (number, got, want)
    assert _value('=BAHTTEXT("abc")') == "#VALUE!"
    assert _value("=BAHTTEXT()") == "#VALUE!"
    assert _value("=BAHTTEXT(A3)") == "ห้าบาทถ้วน"


# ------------------------------------------------------------- file spelling
def _file_wb():
    return _book([
        '=LEFTB("あいう",4)',
        '=LENB("あいう")',
        '=ASC("ＡＢＣ")',
        '=JIS("ABC")',
        "=BAHTTEXT(1234)",
        "=PHONETIC(A2)",
        '=REPLACEB("hello",2,3,"X")'])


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
    # The byte/width nine and PHONETIC ride bare;
    # BAHTTEXT rides _xlfn. (bare reads #NAME? in
    # LibreOffice, _xlfn. calculates — verified).
    for name in ("LEFTB", "LENB", "ASC", "JIS",
                 "PHONETIC", "REPLACEB"):
        assert f"{name}(" in text, name
        assert f"_xlfn.{name}" not in text, name
    assert "_xlfn.BAHTTEXT(" in text
    values = evaluate_workbook(import_xlsx(data))[0]
    assert values["K1"] == "あい"
    assert values["K2"] == 6
    assert values["K3"] == "ABC"
    assert values["K4"] == "ＡＢＣ"
    assert values["K5"] == \
        "หนึ่งพันสองร้อยสามสิบสี่บาทถ้วน"
    assert values["K6"] == "東京"
    assert values["K7"] == "hXo"


def test_ods_spelling_and_round_trip():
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
    # Bare in ODS for the nine and PHONETIC (PHONETIC
    # is preserved there but LibreOffice reads it
    # #NAME? — verified — so the note names it);
    # BAHTTEXT rides COM.MICROSOFT. and calculates
    # (verified by conversion).
    for name in ("LEFTB(", "LENB(", "ASC(", "JIS(",
                 "PHONETIC(", "REPLACEB("):
        assert name in content, name
    assert "COM.MICROSOFT.BAHTTEXT(" in content
    notes = export_notes(wb, "ods")
    assert any("PHONETIC" in note for note in notes), notes
    for name in ("LEFTB", "BAHTTEXT", "ASC", "JIS"):
        assert not any(name in note for note in notes), name
    values = evaluate_workbook(import_ods(data))[0]
    assert values["K1"] == "あい"
    assert values["K2"] == 6
    assert values["K5"] == \
        "หนึ่งพันสองร้อยสามสิบสี่บาทถ้วน"
    assert values["K6"] == "東京"


def test_defined_name_cannot_shadow_new_functions():
    from backend.spreadsheet import defined_name_from_spec
    for name in ("LEFTB", "RIGHTB", "MIDB", "LENB",
                 "FINDB", "SEARCHB", "REPLACEB", "ASC",
                 "JIS", "PHONETIC", "BAHTTEXT"):
        result = defined_name_from_spec(
            {"name": name, "ref": "Data!$A$1"},
            [], ["Data"])
        assert "entry" not in result, name
        assert "formula word" in result["error"], name


def test_existing_defined_name_keeps_its_meaning():
    wb = _book(["=Asc(5)", "=Lenb(5)"],
               names=[
                   {"name": "Asc",
                    "ref": "LAMBDA(n,n+1000)"},
                   {"name": "Lenb",
                    "ref": "LAMBDA(n,n+2000)"}])
    from backend.spreadsheet import evaluate_workbook
    values = evaluate_workbook(wb)[0]
    assert values["K1"] == 1005
    assert values["K2"] == 2005


def test_known_functions_count():
    from backend.spreadsheet import KNOWN_FUNCTIONS
    assert len(KNOWN_FUNCTIONS) == 505  # +SINGLE P51B102-F  # P51B89-F CELL: 502 -> 503


# ------------------------------------------------------------- JS mirror
def test_js_mirror_p49_family():
    script = """
import * as C from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = JSON.parse(process.argv[1]);
const book = C.normalizeWorkbook(wb);
console.log(JSON.stringify(C.evaluateWorkbook(book)[0]));
"""
    formulas = [
        '=LENB("あいう")',
        '=LENB("aあb")',
        '=LENB("😀")',
        '=LEFTB("あいう",3)',
        '=RIGHTB("あいう",3)',
        '=MIDB("あいう",2,2)',
        '=FINDB("い","あいう")',
        '=SEARCHB("L?","hello")',
        '=REPLACEB("あいう",2,2,"X")',
        '=ASC("ＡＢＣアイウガ")',
        '=JIS("ABCｱｲｳｶﾞ")',
        '=JIS("ｳﾞ")',
        "=PHONETIC(A2)",
        "=PHONETIC(A2:A3)",
        "=BAHTTEXT(1234)",
        "=BAHTTEXT(0.48)",
        "=BAHTTEXT(-2.5)",
        "=BAHTTEXT(1.005)",
        '=LEFTB("hello",-1)',
        '=FINDB("z","hello")']
    wb = _book(formulas)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         json.dumps(wb)],
        check=False, cwd=_ROOT, capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    expected = [
        6, 4, 4, "あ ", " う", "  ", 3, 3, " X う",
        "ABCｱｲｳｶﾞ", "ＡＢＣアイウガ", "ウ゛",
        "東京", "東京",
        "หนึ่งพันสองร้อยสามสิบสี่บาทถ้วน",
        "สี่สิบแปดสตางค์",
        "ลบสองบาทห้าสิบสตางค์",
        "หนึ่งบาทหนึ่งสตางค์",
        "#VALUE!", "#VALUE!"]
    for i, want in enumerate(expected, 1):
        got = values[f"K{i}"]
        assert got == want, (i, got, want)
