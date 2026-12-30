"""P11-STRESS-DOCS: stress/edge on the Phase 11 wave-1 surfaces.

Poster export abuse, sheet charts/sort/filter edge data, malformed
XLSX import, palette search abuse, artwork manifest tampering, and
document/slide template injection in exports. Every abuse case must
end in an honest error or a bounded result — never a hang, a 500,
silent data loss, or an injected formula/script in an exported file.
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402


def _wb(cells, name="Sheet1", **sheet_kw):
    return {"sangam_sheet": 1, "sheets": [
        {"name": name,
         "cells": {k: (v if isinstance(v, dict) else {"v": v})
                   for k, v in cells.items()},
         **sheet_kw}]}


# ------------------------------------------------------------------- poster
def test_layout_shortcut_bad_input_is_honest_error():
    from backend.poster_design import PosterDesignError, canonical_poster_content
    for bad in ('{"layout":[]}', '{"layout":123}',
                '{"layout":"festival","preset":[]}',
                '{"layout":"festival","width":"x","height":1000}',
                '{"layout":"festival","width":99999}',
                '{"layout":"festival","height":1000}',
                '{"layout":"festival","texts":[]}',
                '{"layout":"festival","texts":{"Title":123}}',
                '{"layout":"festival","background":"red"}'):
        with pytest.raises(PosterDesignError):
            canonical_poster_content(bad)
    ok = json.loads(canonical_poster_content(
        '{"layout":"festival","width":800,"height":1000,'
        '"texts":{"Title":"Hi"}}'))
    assert (ok["width"], ok["height"]) == (800, 1000)


def test_poster_huge_numbers_and_artwork_tampering_refused():
    from backend.poster_design import PosterDesignError, artwork_bytes, validate_poster_design
    with pytest.raises(PosterDesignError):
        validate_poster_design({"width": 10 ** 400, "height": 1000,
                                "layers": []})
    assert artwork_bytes("../../etc/passwd") is None
    assert artwork_bytes("god-shiv/../../secret") is None
    for source in ({"kind": "artwork", "artwork_id": "../god-shiv"},
                   {"kind": "artwork", "artwork_id": "god-shiv-320"},
                   {"kind": "file", "file_id": "../../etc/passwd"}):
        with pytest.raises(PosterDesignError):
            validate_poster_design({
                "width": 400, "height": 400, "layers": [
                    {"id": "i", "type": "image", "x": 0, "y": 0,
                     "w": 100, "h": 100, "source": source}]})


def test_poster_nowrap_tall_text_overlay_is_budgeted(real_pil):
    """A 4px-wide, 8000px-tall nowrap layer must not allocate a
    padded overlay far past the export pixel budget."""
    from backend.poster_design import PosterDesignError, render_poster_png, validate_poster_design
    design = validate_poster_design({
        "version": 1, "width": 4000, "height": 4000, "background": None,
        "layers": [{"id": "t", "type": "text", "name": "T", "x": 0, "y": 0,
                    "w": 4, "h": 8000, "text": "W" * 1000, "font": "body",
                    "font_size": 800, "wrap": False, "italic": True,
                    "color": "#262019"}]})
    with pytest.raises(PosterDesignError):
        render_poster_png(design, scale=3)


def test_poster_long_word_narrow_box_renders_fast(real_pil, monkeypatch):
    from unittest.mock import Mock

    from backend import poster_design
    from backend.poster_design import render_poster_png, validate_poster_design

    measure = Mock(wraps=poster_design._measure_line)
    monkeypatch.setattr(poster_design, "_measure_line", measure)
    design = validate_poster_design({
        "version": 1, "width": 400, "height": 400, "background": "#FFFFFF",
        "layers": [{"id": "t", "type": "text", "name": "T", "x": 0, "y": 0,
                    "w": 40, "h": 400, "text": "W" * 1000, "font": "body",
                    "font_size": 48, "wrap": True, "color": "#262019"}]})
    start = time.monotonic()
    png = render_poster_png(design, scale=1)
    assert time.monotonic() - start < 10
    # Seven visible lines, each with a binary search of at most ten steps.
    # Never measure the hundreds of rows clipped by the layer.
    assert 0 < measure.call_count < 100
    assert real_pil.open(io.BytesIO(png)).size == (400, 400)


def test_poster_extreme_aspect_image_cover_is_fast(real_pil):
    from backend.poster_design import render_poster_png, validate_poster_design
    buf = io.BytesIO()
    real_pil.new("RGB", (1, 4000), (255, 0, 0)).save(buf, "PNG")
    src = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    design = validate_poster_design({
        "version": 1, "width": 400, "height": 400, "background": "#FFFFFF",
        "layers": [{"id": "i", "type": "image", "name": "I", "x": 0, "y": 0,
                    "w": 400, "h": 400, "fit": "cover",
                    "source": {"kind": "data", "data_url": src}}]})
    start = time.monotonic()
    png = render_poster_png(design, scale=1)
    assert time.monotonic() - start < 10
    img = real_pil.open(io.BytesIO(png)).convert("RGB")
    assert img.getpixel((200, 200))[0] > 200  # the red picture, cropped


def test_poster_huge_source_image_refused_before_decode(real_pil):
    """A tiny file declaring enormous dimensions is refused from its
    header, not decoded into gigabytes."""
    from backend.poster_design import PosterDesignError, render_poster_png, validate_poster_design
    buf = io.BytesIO()
    real_pil.new("L", (12000, 12000), 0).save(
        buf, "PNG", optimize=True)
    src = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    if len(src) > 350_000:
        pytest.skip("fixture too large for an inline layer")
    design = validate_poster_design({
        "version": 1, "width": 400, "height": 400, "background": "#FFFFFF",
        "layers": [{"id": "i", "type": "image", "name": "I", "x": 0, "y": 0,
                    "w": 400, "h": 400, "fit": "fill",
                    "source": {"kind": "data", "data_url": src}}]})
    with pytest.raises(PosterDesignError):
        render_poster_png(design, scale=1)


def test_poster_jpg_flatten_and_svg_control_chars(real_pil):
    from backend.poster_design import export_poster_svg, render_poster_jpeg, validate_poster_design
    design = validate_poster_design({
        "version": 1, "width": 100, "height": 100, "background": None,
        "layers": [
            {"id": "s", "type": "shape", "name": "S", "x": 0, "y": 0,
             "w": 100, "h": 100, "shape": "rect", "fill": "#FF0000",
             "opacity": 0.5},
            {"id": "t", "type": "text", "name": "T", "x": 0, "y": 0,
             "w": 100, "h": 40, "text": "a\x00b<script>", "font": "body",
             "font_size": 20, "color": "#262019"}]})
    img = real_pil.open(io.BytesIO(render_poster_jpeg(design, 1)))
    assert img.mode == "RGB"  # transparency flattened onto paper white
    r, g, _b = img.convert("RGB").getpixel((50, 90))
    assert r > 240 and 100 < g < 160  # half-red over white, not black
    svg = export_poster_svg(design)
    assert "\x00" not in svg and "<script>" not in svg
    assert "&lt;scrip" in svg  # wrapped across tspans


# -------------------------------------------------------------------- sheet
def test_sort_never_rewrites_other_sheet_refs():
    from backend.spreadsheet import sort_range
    wb = {"sangam_sheet": 1, "sheets": [
        {"name": "Main", "cells": {
            "A1": {"v": "Name"}, "B1": {"v": "Score"},
            "A2": {"v": "b"}, "B2": {"v": "2"},
            "C2": {"v": "=Other!A2"}, "D2": {"v": "=SUM(Other!B2:B3)"},
            "A3": {"v": "a"}, "B3": {"v": "1"},
            "C3": {"v": "=Main!B3"}}},
        {"name": "Other", "cells": {"A2": {"v": "keep"}, "B2": {"v": "5"},
                                    "B3": {"v": "6"}}}]}
    cells = sort_range(wb, 0, "A1:D3", 2)["sheets"][0]["cells"]
    # b-row moved to row 3; its Other! refs still point at Other's rows.
    assert cells["C3"]["v"] == "=Other!A2"
    assert cells["D3"]["v"] == "=SUM(Other!B2:B3)"
    # A qualified ref to the sorted sheet itself follows its cell.
    assert cells["C2"]["v"] == "=Main!B2"


def test_sort_descending_keeps_tie_order_and_blanks_last():
    from backend.spreadsheet import sort_range
    wb = _wb({"A1": "k", "B1": "id", "A2": "1", "B2": "first",
              "A3": "1", "B3": "second", "A4": "2", "B4": "third",
              "B5": "blank-row"})
    out = sort_range(wb, 0, "A1:B5", 1, descending=True)
    ids = [out["sheets"][0]["cells"].get(f"B{r}", {}).get("v")
           for r in (2, 3, 4, 5)]
    assert ids == ["third", "first", "second", "blank-row"]


def test_sheet_huge_int_chart_sort_format_do_not_crash():
    from backend.spreadsheet import chart_data, format_value, sort_range
    big = "9" * 400
    wb = _wb({"A1": "x", "B1": "y", "A2": "a", "B2": big,
              "A3": "b", "B3": "2"},
             charts=[{"id": "c", "kind": "bar", "title": "",
                      "range": "A1:B3"}])
    data = chart_data(wb, 0, wb["sheets"][0]["charts"][0])
    assert data["labels"] == ["b"]  # unplottable huge value dropped
    out = sort_range(wb, 0, "A1:B3", 2)
    assert out["sheets"][0]["cells"]["A3"]["v"] == "a"  # huge sorts last
    assert format_value(10 ** 400, "currency")
    assert format_value(10 ** 400, "percent")


def test_csv_export_formula_injection_guarded():
    from backend.spreadsheet import export_csv
    wb = _wb({"A1": '="=2+2"', "A2": '="\t=2+2"', "A3": '=" +2+2"',
              "A4": '="@SUM(A1:A2)"', "A5": "plain"})
    text = export_csv(wb).decode()
    for line in text.strip().splitlines():
        assert not line.lstrip(" \t").startswith(("=", "+", "@")), line
    assert "plain" in text


def test_sparse_sheet_export_is_bounded():
    """One cell in the far corner must not amplify into a million-cell
    HTML/PDF/CSV export."""
    from backend.document_export import DocumentExportError, export_document
    content = json.dumps(_wb({"GR5000": "x"}))
    for fmt in ("html", "pdf", "csv", "docx", "txt", "md"):
        with pytest.raises(DocumentExportError):
            export_document("t", content, "sheet", fmt)
    # XLSX stays sparse-native and keeps working.
    assert export_document("t", content, "sheet", "xlsx").data[:2] == b"PK"


def test_xlsx_import_malformed_chart_and_width_and_overflow():
    from backend.spreadsheet import SpreadsheetError, import_xlsx
    from openpyxl import Workbook
    # Absurd column width must not crash the import.
    book = Workbook()
    ws = book.active
    ws["A1"] = "x"
    ws.column_dimensions["A"].width = 1e308
    buf = io.BytesIO()
    book.save(buf)
    assert import_xlsx(buf.getvalue())["sheets"][0]["cells"]["A1"]["v"] == "x"
    # More sheets than Sangam holds: honest refusal, not silent loss.
    book = Workbook()
    for i in range(25):
        sheet = book.create_sheet(f"S{i}") if i else book.active
        sheet["A1"] = f"v{i}"
    buf = io.BytesIO()
    book.save(buf)
    with pytest.raises(SpreadsheetError):
        import_xlsx(buf.getvalue())
    # A filled cell beyond the sheet caps: honest refusal.
    book = Workbook()
    book.active["A6000"] = "far"
    buf = io.BytesIO()
    book.save(buf)
    with pytest.raises(SpreadsheetError):
        import_xlsx(buf.getvalue())


def test_xlsx_export_control_chars_and_chart_title():
    from backend.spreadsheet import export_xlsx, import_xlsx
    wb = _wb({"A1": "x\x00y", "B1": "y", "A2": "a", "B2": "2"},
             charts=[{"id": "c", "kind": "bar", "title": "t\x01",
                      "range": "A1:B2"}])
    data = export_xlsx(wb)
    back = import_xlsx(data)
    assert back["sheets"][0]["cells"]["A1"]["v"] == "xy"


# --------------------------------------------------------- documents/slides
def test_document_export_injection_and_control_chars():
    from backend.document_export import export_document
    html = export_document(
        '<script>alert(1)</script>',
        '# Hi <img src=x onerror=alert(1)>\n\n| a |\n|---|\n| <b>x</b> |',
        "document", "html").data.decode()
    assert "<script>alert" not in html and "onerror=alert(1)>" not in html
    assert "&lt;script&gt;" in html
    # Word/PowerPoint/Excel refuse XML-illegal characters; Sangam strips
    # them instead of crashing the export.
    assert export_document("t", "hello\x00world", "document", "docx").data
    assert export_document("Bad/Title: [x]", "| a |\n|---|\n| =2+2 |",
                           "document", "xlsx").data[:2] == b"PK"


def test_document_xlsx_cells_are_not_formulas():
    from backend.document_export import export_document
    from openpyxl import load_workbook
    data = export_document("t", "| a |\n|---|\n| =2+2 |\n| +2+2 |",
                           "document", "xlsx").data
    ws = load_workbook(io.BytesIO(data)).active
    values = [c.value for row in ws.iter_rows() for c in row if c.value]
    assert all(not str(v).startswith(("=", "+")) for v in values), values


def test_markdown_cleaning_is_not_quadratic():
    from backend.document_export import export_document
    start = time.monotonic()
    out = export_document("t", "[" * 100_000, "document", "html")
    assert time.monotonic() - start < 10
    assert out.data


def _deck_with_image(real_pil, notes=""):
    buf = io.BytesIO()
    real_pil.new("RGB", (10, 10), (255, 0, 0)).save(buf, "JPEG")
    src = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    slide = {"id": "s1", "layout": "blank", "notes": notes, "blocks": [
        {"id": "b1", "kind": "image", "x": 6, "y": 6, "w": 40, "h": 40,
         "src": src, "alt": "x"}]}
    return {"sangam_slides": 1, "theme": "paper",
            "slides": [slide, dict(slide, id="s2")]}


def test_slide_pdf_images_are_registered(real_pil):
    """Every /ImN the content stream draws must exist in the page
    resources (the XObject dict was empty / wrong for slide 2)."""
    from backend.document_export import export_document
    content = json.dumps(_deck_with_image(real_pil))
    for fmt in ("pdf", "handout"):
        data = export_document("t", content, "slides", fmt).data
        assert b"/XObject <<  >>" not in data, fmt
        assert data.count(b"/Subtype /Image") >= 1, fmt


def test_handout_long_notes_are_not_silently_cut(real_pil):
    from backend.document_export import export_document
    deck = _deck_with_image(real_pil, notes="one\ntwo\nthree\nfour\nfive")
    result = export_document("t", json.dumps(deck), "slides", "handout")
    assert "notes" in result.note.lower()
    assert b"..." in result.data or b"four" in result.data


def test_deck_markdown_alt_and_notes_cannot_inject():
    from backend.slide_deck import deck_to_markdown, parse_deck
    deck = parse_deck(json.dumps({
        "sangam_slides": 1, "theme": "paper", "slides": [{
            "id": "s1", "layout": "blank",
            "notes": "ok\n---\n# Injected slide",
            "blocks": [{"id": "b1", "kind": "image", "x": 6, "y": 6,
                        "w": 40, "h": 40,
                        "src": "https://example.com/x.png",
                        "alt": "x](https://evil.example) ![y"}]}]}))
    md = deck_to_markdown(deck)
    assert "](https://evil.example)" not in md
    assert "\n---\n# Injected" not in md


def test_slide_huge_numbers_do_not_crash():
    from backend.slide_deck import parse_deck
    deck = parse_deck(json.dumps({
        "sangam_slides": 1, "slides": [{"blocks": [
            {"kind": "text", "x": 10 ** 400, "text": "hi"}]}]}))
    assert deck["slides"][0]["blocks"][0]["x"] == 6  # default, clamped


# ------------------------------------------------------------------- palette
def test_palette_search_abuse_is_bounded():
    src = (_ROOT / "mainfiles/frontend/js/features/workflows/"
           "workflows.js").read_text(encoding="utf-8")
    assert 'maxlength="80"' in src  # search box cannot take a paste-bomb
    assert ".slice(0, 80)" in src   # matcher itself caps the query
    assert "new Set(" in src.split("paletteRecentTypes")[1][:600]  # dedupe


def test_sheet_print_and_sort_js_mirror_guards():
    core = (_ROOT / "mainfiles/frontend/js/features/create/"
            "spreadsheet_core.js").read_text(encoding="utf-8")
    # Descending sort must not reverse equal-key rows (stable both ways).
    assert "reverse()" not in core.split("export function sortRange")[1] \
        .split("export function sheetTemplate")[0]
    grid = (_ROOT / "mainfiles/frontend/js/features/create/"
            "spreadsheet.js").read_text(encoding="utf-8")
    assert "250000" in grid  # print view grid-cell cap, like the backend


def test_js_sort_qualified_refs_and_ties():
    script = """
import { sortRange } from './mainfiles/frontend/js/features/create/spreadsheet_core.js';
const wb = { sangam_sheet: 1, sheets: [
  { name: 'Main', cells: { A1:{v:'Name'}, B1:{v:'Score'}, A2:{v:'b'}, B2:{v:'2'},
    C2:{v:'=Other!A2'}, A3:{v:'a'}, B3:{v:'1'} } },
  { name: 'Other', cells: { A2:{v:'keep'} } } ] };
const out = sortRange(wb, 0, 'A1:C3', 2);
console.log(out.sheets[0].cells.C3.v);
const wb2 = { sangam_sheet: 1, sheets: [{ name: 'S', cells: {
  A1:{v:'k'}, B1:{v:'id'}, A2:{v:'1'}, B2:{v:'first'},
  A3:{v:'1'}, B3:{v:'second'}, A4:{v:'2'}, B4:{v:'third'} } }] };
const out2 = sortRange(wb2, 0, 'A1:B4', 1, { descending: true });
console.log([2,3,4].map((r) => out2.sheets[0].cells['B'+r].v).join(','));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.splitlines() == ["=Other!A2", "third,first,second"]
