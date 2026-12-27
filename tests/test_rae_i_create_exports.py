"""Round AE lane I: create exports whole (slides/sheets/poster/
motion/diagram), reproduced before fixing.

- Slides PDF/HTML dropped speaker notes with no word (PowerPoint,
  handout, Word, text and Markdown all carry them).
- Diagram SVG kept XML-illegal control characters (unreadable
  file) and a lone surrogate crashed the download.
- A sheet chart vanished silently in CSV/text/Markdown/Word/ODT.
- Poster SVG showed text lines below the layer box that the
  editor and PNG clip away.
- Motion storyboard step time accepted NaN (and True as 1s).
"""
import io
import json
import os
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

import pytest  # noqa: E402


def _deck(notes="SECRETNOTE remember budget"):
    return json.dumps({"sangam_slides": 1, "theme": "paper", "slides": [
        {"id": "s1", "layout": "blank", "notes": notes, "blocks": [
            {"id": "b1", "kind": "text", "x": 5, "y": 5, "w": 90,
             "h": 20, "text": "Hello slide", "size": 32}]}]})


def test_slides_pdf_html_name_dropped_speaker_notes():
    from backend.document_export import export_document

    for fmt in ("pdf", "html"):
        result = export_document("T", _deck(), "slides", fmt)
        assert b"SECRETNOTE" not in result.data
        assert "speaker notes are not in" in result.note.lower(), fmt
        assert "handout" in result.note.lower(), fmt
    # Markdown slides lose them the same way.
    md = "# Hello\n- point\n> Speaker notes: SECRETNOTE\n"
    for fmt in ("pdf", "html"):
        result = export_document("T", md, "slides", fmt)
        assert "speaker notes are not in" in result.note.lower(), fmt
    # No notes -> no warning; carrying formats stay quiet.
    plain = export_document("T", _deck(notes=""), "slides", "pdf")
    assert "speaker notes" not in plain.note.lower()
    handout = export_document("T", _deck(), "slides", "handout")
    assert b"SECRETNOTE" in handout.data
    assert "speaker notes are not in" not in handout.note.lower()


def test_diagram_svg_is_readable_xml_with_odd_labels():
    from backend.diagram_import import export_standalone_svg

    doc = {"schema_version": 1, "diagram_type": "architecture",
           "meta": {"title": "T\x00itle\ud800", "evidence": "illustrative"},
           "components": [
               {"id": "A", "type": "service", "label": "Al\x07pha\ud800"},
               {"id": "B", "type": "service", "label": "Beta"}],
           "connections": [{"id": "e1", "from": "A", "to": "B",
                            "label": "go\x01now\udfff"}]}
    svg = export_standalone_svg(doc)
    svg.encode("utf-8")  # a surrogate must not crash the download
    ET.fromstring(svg)  # and the file must be readable XML
    assert "Alpha" in svg and "gonow" in svg


def _sheet_with_chart():
    from backend.spreadsheet import normalize_workbook, serialize_workbook

    wb = {"sangam_sheet": 1, "active": 0, "sheets": [{
        "name": "Data",
        "cells": {"A1": {"v": "Name"}, "B1": {"v": "Amt"},
                  "A2": {"v": "x"}, "B2": {"v": "5"},
                  "A3": {"v": "y"}, "B3": {"v": "9"}},
        "charts": [{"id": "c1", "kind": "bar", "title": "Sales",
                    "range": "A1:B3"}]}]}
    return serialize_workbook(normalize_workbook(wb))


def test_sheet_chart_drop_is_named():
    from backend.document_export import export_document

    content = _sheet_with_chart()
    for fmt in ("csv", "txt", "md", "docx", "odt"):
        result = export_document("T", content, "sheet", fmt)
        assert "chart" in result.note.lower(), (fmt, result.note)
    # Formats that carry the chart stay quiet about it.
    for fmt in ("xlsx", "html", "pptx", "odp"):
        result = export_document("T", content, "sheet", fmt)
        data = result.data
        if fmt in ("xlsx", "pptx", "odp"):
            archive = zipfile.ZipFile(io.BytesIO(data))
            data = b"".join(archive.read(n) for n in archive.namelist())
        assert b"Sales" in data, fmt
        assert "chart" not in result.note.lower(), (fmt, result.note)


def test_poster_svg_clips_text_to_layer_box_like_editor():
    from backend.poster_design import export_poster_svg, validate_poster_design

    design = validate_poster_design({
        "version": 1, "width": 800, "height": 600,
        "background": "#ffffff", "layers": [{
            "id": "l1", "type": "text", "name": "T", "x": 10, "y": 10,
            "w": 700, "h": 60, "text": "\n".join(
                f"line{i}" for i in range(20)),
            "font_size": 40, "color": "#000000"}]})
    # validate normalises width/height keys; export must clip.
    svg = export_poster_svg(design)
    ET.fromstring(svg)
    assert "clipPath" in svg and 'clip-path="url(#clip-text-l1)"' in svg


def test_motion_step_time_must_be_a_real_number():
    from backend.motion_explainer import SceneValidationError, validate_steps

    for bad in (float("nan"), float("inf"), True, "soon"):
        with pytest.raises(SceneValidationError):
            validate_steps([{"title": "a", "t": bad}])
    assert validate_steps([{"title": "a", "t": 2.5}]) == [
        {"title": "a", "t": 2.5}]
