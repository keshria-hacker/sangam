"""
skills/docgen.py — Batch 5: deterministic document generation, stdlib only.

docx / xlsx / pptx are ZIP + XML, built with ``zipfile`` + templated XML
— no new dependencies. PDF is a minimal hand-rolled writer (no PDF
library was installed in the venv: reportlab/fpdf are absent; python-docx,
python-pptx and openpyxl ARE present but deliberately not used, so the
generators stay dependency-free and byte-identical anywhere).

Each generator is verifiable without opening an app:
  docx/xlsx/pptx -> valid ZIP with the right content types
  pdf            -> bytes start with ``%PDF``

``sections`` is a list of {"heading": ..., "body": ...}; ``rows`` is a
list of row lists for xlsx. ``title`` becomes the document title.

Edit (P3-52, adapted from the upstream document skills' edit
approach — unpack, edit the XML, re-zip — rewritten for Sangam's
stdlib generators): ``edit_document`` does a find-and-replace over a
generated file's text. For docx/pptx it first merges the text runs of
each paragraph, so a phrase split across runs is still findable (the
upstream ``merge_runs.py`` problem); xlsx replaces inside each shared
string. PDF has no in-place edit in the minimal hand-rolled writer —
edit a PDF by regenerating it from sections (see the pdf skill).
"""
from __future__ import annotations

import io
import xml.etree.ElementTree as _ET
import zipfile
from xml.sax.saxutils import escape as _xml_escape

from ..xml_safety import parse_xml_no_entities

# Namespaces ET must preserve as prefixes when re-serialising edited XML
# (Word/PowerPoint/Excel accept any prefix, but keeping the familiar
# ones avoids confusing downstream tools).
_ET.register_namespace("w", "http://schemas.openxmlformats.org/wordprocessingml/2006/main")
_ET.register_namespace("a", "http://schemas.openxmlformats.org/drawingml/2006/main")
_ET.register_namespace("p", "http://schemas.openxmlformats.org/presentationml/2006/main")
_ET.register_namespace("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

EXTENSIONS = {"docx": "docx", "xlsx": "xlsx", "pptx": "pptx", "pdf": "pdf",
              "md": "md", "txt": "txt", "html": "html", "csv": "csv"}
# P51B107-F: plain words, never an echo of the asked-for format
# (a 5,000-character format came back whole in the refusal).
UNSUPPORTED_GENERATE = (
    "That document format is not available. Sangam can make "
    "docx, xlsx, pptx, pdf, md, txt, html and csv files.")
UNSUPPORTED_EDIT = (
    "That document format cannot be edited here. Sangam can "
    "edit docx, xlsx, pptx, md, txt, html and csv files; a PDF "
    "cannot be changed in place.")
MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
}


def _clean_text(text) -> str:
    """P51B4-B: characters no document format can carry.

    Control bytes (\x00, \x0b, ...) made the office XML invalid so
    Word/Excel refused the whole file, and a lone surrogate (which
    small models and broken imports do produce) crashed generation
    with a raw UnicodeEncodeError. Drop the invisible controls,
    show a replacement mark for a broken character — the readable
    words around them always survive.
    """
    out = []
    for ch in str(text or ""):
        code = ord(ch)
        if ch in "\t\n\r":
            out.append(ch)
        elif code < 0x20 or code == 0x7F or code in (0xFFFE, 0xFFFF):
            continue
        elif 0xD800 <= code <= 0xDFFF:
            out.append("\uFFFD")
        else:
            out.append(ch)
    return "".join(out)


def _esc(text: str) -> str:
    return _xml_escape(_clean_text(text))


# P51B3-B: no silent loss at the document door. Callers (people and
# small models alike) send ".pdf", " PDF ", "markdown", sections keyed
# title/text instead of heading/body, a plain ``content`` string, rows
# for a prose format, or sections for a spreadsheet. Each used to be
# dropped quietly and the customer got a successful-looking file with
# their words missing. Normalise the shapes instead of discarding.
_FORMAT_ALIASES = {"markdown": "md", "text": "txt", "plain": "txt",
                   "htm": "html", "word": "docx", "excel": "xlsx",
                   "powerpoint": "pptx", "slides": "pptx"}


def normalize_format(fmt: str) -> str:
    cleaned = str(fmt or "").strip().lower().lstrip(".")
    return _FORMAT_ALIASES.get(cleaned, cleaned)


def _cell_text(value) -> str:
    """One cell as readable text: nested data as JSON, never the
    Python repr (``{'a': 1}``) a customer cannot use."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        import json as _json

        return _clean_text(_json.dumps(value, ensure_ascii=False))
    return _clean_text(value)


def _norm_sections(sections) -> list[dict]:
    out = []
    for sec in sections or []:
        if isinstance(sec, str):
            if sec.strip():
                out.append({"heading": "", "body": sec})
            continue
        if not isinstance(sec, dict):
            continue
        heading = sec.get("heading") or sec.get("title") or ""
        body = sec.get("body") or sec.get("text") \
            or sec.get("content") or ""
        if heading or body:
            out.append({"heading": _cell_text(heading),
                        "body": _cell_text(body)})
    return out


def _norm_rows(rows) -> list[list]:
    return [list(row) if isinstance(row, (list, tuple)) else [row]
            for row in (rows or [])]


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _sections_paras(title: str, sections: list[dict],
                    rows: list[list] | None = None) -> list[tuple[str, str]]:
    """(style, text) paragraphs: title, then heading/body per section,
    then any table rows as tab-joined lines (rows sent to a prose
    format are the customer's words, not noise to drop)."""
    paras = [("Title", title)]
    for sec in _norm_sections(sections):
        if sec.get("heading"):
            paras.append(("Heading1", sec["heading"]))
        if sec.get("body"):
            paras.append(("Normal", sec["body"]))
    for row in _norm_rows(rows):
        paras.append(("Normal",
                      "\t".join(_cell_text(c) for c in row)))
    return paras


def _docx_run(text: str) -> str:
    # P51B3-B: a raw newline inside <w:t> is not a line break in Word
    # and edge spaces are trimmed without xml:space="preserve" — both
    # silently changed the customer's text. Emit real breaks.
    parts = []
    for i, chunk in enumerate(str(text).split("\n")):
        if i:
            parts.append("<w:br/>")
        if chunk:
            parts.append(
                f'<w:t xml:space="preserve">{_esc(chunk)}</w:t>')
    return "<w:r>" + "".join(parts) + "</w:r>"


# ------------------------------------------------------------------ docx
def generate_docx(title: str, sections: list[dict] | None = None,
                  rows: list[list] | None = None) -> bytes:
    body = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
        f"{_docx_run(text)}</w:p>"
        for style, text in _sections_paras(title, sections or [], rows)
    )
    return _zip({
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>"),
        "word/document.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>"),
    })


# ------------------------------------------------------------------ xlsx
def _col_letters(ci: int) -> str:
    letters = ""
    n = ci + 1
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def generate_xlsx(title: str, rows: list[list] | None = None,
                  sections: list[dict] | None = None) -> bytes:
    # P51B3-B: numbers used to land as text ("42"), so SUM and sorting
    # silently did nothing; None became the word "None"; column refs
    # broke past ZZ; sections sent to a spreadsheet vanished. Numbers
    # stay numbers, blanks stay blank, words (including "=SUM(...)")
    # stay shared strings and never become formulas.
    all_rows: list[list] = [[title]] + _norm_rows(rows)
    for sec in _norm_sections(sections):
        all_rows.append([sec.get("heading") or "",
                         sec.get("body") or ""])
    strings: list[str] = []
    index: dict[str, int] = {}

    def sidx(value: str) -> int:
        if value not in index:
            index[value] = len(strings)
            strings.append(value)
        return index[value]

    def cell_xml(ci: int, ri: int, v) -> str:
        ref = f"{_col_letters(ci)}{ri}"
        if v is None:
            return f'<c r="{ref}"/>'
        if isinstance(v, bool):
            return f'<c r="{ref}" t="b"><v>{1 if v else 0}</v></c>'
        if isinstance(v, float) and v != v or \
                isinstance(v, float) and v in (float("inf"), float("-inf")):
            # P51B4-B: <v>nan</v> is not a number Excel accepts — the
            # file was refused whole. Keep the word visible as text.
            return f'<c r="{ref}" t="s"><v>{sidx(str(v))}</v></c>'
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v!r}</v></c>'
        text = _cell_text(v)
        if len(text) > 32767:
            # Excel's hard per-cell limit: past it Excel silently
            # truncates on open. Refuse plainly instead of losing
            # the customer's words without a word said.
            raise ValueError(
                f"one spreadsheet cell has {len(text):,} characters; "
                "Excel keeps at most 32,767 in a cell. Split that "
                "text across cells or use a Word/PDF document.")
        return f'<c r="{ref}" t="s"><v>{sidx(text)}</v></c>'

    sheet_rows = []
    for ri, row in enumerate(all_rows, start=1):
        cells = "".join(cell_xml(ci, ri, v) for ci, v in enumerate(row))
        sheet_rows.append(f"<row r=\"{ri}\">{cells}</row>")
    shared = "".join(
        f'<si><t xml:space="preserve">{_esc(s)}</t></si>'
        for s in strings)
    return _zip({
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
            "</Types>"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheets><sheet name=\"Sheet1\" sheetId=\"1\" r:id=\"rId1\" "
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets>'
            "</workbook>"),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
            "</Relationships>"),
        "xl/worksheets/sheet1.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{''.join(sheet_rows)}</sheetData></worksheet>"),
        "xl/sharedStrings.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">{shared}</sst>'),
    })


# ------------------------------------------------------------------ pptx
def _slide_xml(lines: list[str]) -> str:
    paras = "".join(
        f"<a:p><a:r><a:t>{_esc(part)}</a:t></a:r></a:p>"
        for line in lines if line
        for part in str(line).split("\n") if part)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<p:cSld><p:spTree>"
        "<p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"9144000\" cy=\"6858000\"/></a:xfrm></p:grpSpPr>"
        "<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Title\"/><p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>"
        "<p:spPr><a:xfrm><a:off x=\"457200\" y=\"457200\"/><a:ext cx=\"8229600\" cy=\"5943600\"/></a:xfrm></p:spPr>"
        f"<p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>"
        "</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>")


def generate_pptx(title: str, sections: list[dict] | None = None,
                  rows: list[list] | None = None) -> bytes:
    # P51B3-B: every section used to be crammed onto one slide, so a
    # 20-section deck overflowed off the slide and the rest was
    # invisible. One slide per section now (the first also carries
    # the deck title); rows get their own slide instead of vanishing.
    secs = _norm_sections(sections)
    slide_lines: list[list[str]] = []
    # P51B4-B: one slide per section still overflowed when a single
    # section was long (2,000 words) or the rows were many (200) —
    # everything past the slide edge was invisible. Chunk the words
    # and rows across continuation slides so all of it can be seen.
    for i, sec in enumerate(secs):
        head = sec.get("heading") or ""
        body = sec.get("body") or ""
        words = body.split()
        chunks = [" ".join(words[j:j + 90])
                  for j in range(0, len(words), 90)] or [""]
        for k, chunk in enumerate(chunks):
            label = head if k == 0 else (f"{head} (continued)"
                                         if head else "")
            line = f"{label}: {chunk}".strip(": ") if label and chunk \
                else (label or chunk)
            first = [title] if i == 0 and k == 0 else []
            slide_lines.append(first + [line])
    row_lines = ["\t".join(_cell_text(c) for c in row)
                 for row in _norm_rows(rows)]
    for j in range(0, len(row_lines), 12):
        slide_lines.append(
            ([] if slide_lines else [title]) + row_lines[j:j + 12])
    if not slide_lines:
        slide_lines = [[title]]
    n = len(slide_lines)
    overrides = "".join(
        f'<Override PartName="/ppt/slides/slide{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'presentationml.slide+xml"/>' for i in range(1, n + 1))
    sld_ids = "".join(
        f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>'
        for i in range(1, n + 1))
    rels = "".join(
        f'<Relationship Id="rId{i + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        f'relationships/slide" Target="slides/slide{i}.xml"/>'
        for i in range(1, n + 1))
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            + overrides +
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
            "</Types>"),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            "</Relationships>"),
        "ppt/presentation.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
            '<p:sldSz cx="9144000" cy="6858000"/></p:presentation>'),
        "ppt/_rels/presentation.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            + rels +
            f'<Relationship Id="rId{n + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>'
            "</Relationships>"),
        "ppt/slideLayouts/slideLayout1.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldLayout xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">'
            "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
            "<p:grpSpPr><a:xfrm xmlns:a=\"http://schemas.openxmlformats.org/drawingml/2006/main\"><a:off x=\"0\" y=\"0\"/><a:ext cx=\"9144000\" cy=\"6858000\"/></a:xfrm></p:grpSpPr>"
            "</p:spTree></p:cSld></p:sldLayout>"),
        "ppt/slideMasters/slideMaster1.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldMaster xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
            "<p:grpSpPr><a:xfrm xmlns:a=\"http://schemas.openxmlformats.org/drawingml/2006/main\"><a:off x=\"0\" y=\"0\"/><a:ext cx=\"9144000\" cy=\"6858000\"/></a:xfrm></p:grpSpPr>"
            "</p:spTree></p:cSld></p:sldMaster>"),
        "ppt/theme/theme1.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Sangam">'
            "<a:themeElements><a:clrScheme name=\"Sangam\"><a:dk1><a:sysClr val=\"windowText\"/></a:dk1>"
            "<a:lt1><a:sysClr val=\"window\"/></a:lt1></a:clrScheme></a:themeElements></a:theme>"),
    }
    for i, lines in enumerate(slide_lines, start=1):
        files[f"ppt/slides/slide{i}.xml"] = _slide_xml(lines)
        files[f"ppt/slides/_rels/slide{i}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            "</Relationships>")
    return _zip(files)


# ------------------------------------------------------------------ pdf
# P51B3-B: the old writer was one page of Helvetica encoded latin-1
# with "replace" — a Hindi PDF came out as "????", and anything past
# ~44 lines was silently cut off. Now: as many pages as the words
# need, with Sangam's own bundled fonts embedded (Inter for Latin,
# Noto Sans Devanagari for Devanagari) as CIDFontType2/Identity-H
# plus a ToUnicode map, so the text both renders and copies/searches
# as the customer's real words. Stdlib only: the TTF cmap/hmtx tables
# are parsed here; no font library is needed. A character neither
# font has is a plain refusal naming it — never a silent "?".
# Honest limit: glyphs are placed in logical order with the one
# Devanagari reordering every reader notices (ि moves before its
# consonant cluster); conjuncts show their halant instead of a
# ligature. Word/HTML keep full shaping.
import struct as _struct
import zlib as _zlib
from functools import lru_cache as _lru_cache
from pathlib import Path as _Path


class _Ttf:
    def __init__(self, path: _Path, pdf_name: str):
        self.data = path.read_bytes()
        self.pdf_name = pdf_name
        d = self.data
        num_tables = _struct.unpack_from(">H", d, 4)[0]
        tables = {}
        for i in range(num_tables):
            off = 12 + i * 16
            tag = d[off:off + 4].decode("latin-1")
            tables[tag] = _struct.unpack_from(">II", d, off + 8)
        def table(tag):
            off, length = tables[tag]
            return d[off:off + length]
        head = table("head")
        self.units_per_em = _struct.unpack_from(">H", head, 18)[0]
        self.bbox = _struct.unpack_from(">hhhh", head, 36)
        hhea = table("hhea")
        self.ascent, self.descent = _struct.unpack_from(">hh", hhea, 4)
        num_h = _struct.unpack_from(">H", hhea, 34)[0]
        self.num_glyphs = _struct.unpack_from(">H", table("maxp"), 4)[0]
        hmtx = table("hmtx")
        self.advances = [
            _struct.unpack_from(">H", hmtx, min(i, num_h - 1) * 4)[0]
            for i in range(self.num_glyphs)]
        self.cmap = self._parse_cmap(table("cmap"))
        self.used: dict[int, int] = {}  # gid -> codepoint (ToUnicode)

    @staticmethod
    def _parse_cmap(cmap: bytes) -> dict[int, int]:
        num = _struct.unpack_from(">H", cmap, 2)[0]
        subtables = []
        for i in range(num):
            platform, encoding, off = _struct.unpack_from(
                ">HHI", cmap, 4 + i * 8)
            fmt = _struct.unpack_from(">H", cmap, off)[0]
            subtables.append((platform, encoding, fmt, off))
        # Prefer full-Unicode format 12, then BMP format 4.
        subtables.sort(key=lambda t: (t[2] != 12, t[2] != 4))
        out: dict[int, int] = {}
        for _platform, _enc, fmt, off in subtables:
            if fmt == 12:
                n = _struct.unpack_from(">I", cmap, off + 12)[0]
                for g in range(n):
                    start, end, gid = _struct.unpack_from(
                        ">III", cmap, off + 16 + g * 12)
                    for cp in range(start, min(end, start + 0x110000) + 1):
                        out[cp] = gid + (cp - start)
                return out
            if fmt == 4:
                seg_count = _struct.unpack_from(
                    ">H", cmap, off + 6)[0] // 2
                ends = off + 14
                starts = ends + 2 * seg_count + 2
                deltas = starts + 2 * seg_count
                range_offs = deltas + 2 * seg_count
                for s in range(seg_count):
                    end = _struct.unpack_from(
                        ">H", cmap, ends + s * 2)[0]
                    start = _struct.unpack_from(
                        ">H", cmap, starts + s * 2)[0]
                    delta = _struct.unpack_from(
                        ">h", cmap, deltas + s * 2)[0]
                    ro = _struct.unpack_from(
                        ">H", cmap, range_offs + s * 2)[0]
                    if start == 0xFFFF:
                        continue
                    for cp in range(start, end + 1):
                        if ro == 0:
                            gid = (cp + delta) & 0xFFFF
                        else:
                            pos = range_offs + s * 2 + ro \
                                + (cp - start) * 2
                            gid = _struct.unpack_from(">H", cmap, pos)[0]
                            if gid:
                                gid = (gid + delta) & 0xFFFF
                        if gid:
                            out[cp] = gid
                return out
        return out

    def gid(self, ch: str) -> int:
        return self.cmap.get(ord(ch), 0)

    def width(self, text: str, size: float) -> float:
        return sum(self.advances[self.gid(c)] if self.gid(c)
                   else self.units_per_em // 2 for c in text) \
            * size / self.units_per_em


@_lru_cache(maxsize=2)
def _pdf_font(kind: str) -> _Ttf | None:
    fonts = _Path(__file__).resolve().parents[2] / "frontend" \
        / "assets" / "fonts"
    name, pdf_name = (
        ("NotoSansDevanagari-Regular.ttf", "SangamDevanagari")
        if kind == "devanagari" else ("Inter-latin.ttf", "SangamLatin"))
    path = fonts / name
    if not path.is_file():
        return None
    try:
        return _Ttf(path, pdf_name)
    except Exception:  # noqa: BLE001 — damaged bundle: caller refuses plainly
        return None


def _reorder_i(text: str) -> str:
    """Move ि (U+093F) before its consonant cluster for display."""
    chars = list(text)
    out: list[str] = []
    for ch in chars:
        if ch != "\u093f" or not out:
            out.append(ch)
            continue
        i = len(out)
        # Walk back over the cluster: consonant (virama consonant)*
        while i >= 3 and out[i - 2] == "\u094d":
            i -= 2
        i -= 1
        out.insert(max(i, 0), ch)
    return "".join(out)


def generate_pdf(title: str, sections: list[dict] | None = None,
                 rows: list[list] | None = None) -> bytes:
    # (size, text) lines, wrapped by measured width, all pages kept.
    raw: list[tuple[int, str]] = [(16, title or "Document"), (12, "")]
    for sec in _norm_sections(sections):
        if sec.get("heading"):
            raw.append((13, sec["heading"]))
        for para in (sec.get("body") or "").split("\n"):
            raw.append((12, para))
        raw.append((12, ""))
    for row in _norm_rows(rows):
        raw.append((12, "   ".join(_cell_text(c) for c in row)))
    return render_pdf_lines(raw)


def render_pdf_lines(raw: list) -> bytes:
    """Sized text lines -> embedded-font PDF (shared with artifact
    export, which had the same Hindi-becomes-?? defect).

    An item may also be ("image", (data, width, height, filter))
    — a picture already decoded for PDF by the caller (Round
    V-A: slide/document PDF exports named embedded pictures in
    words instead of showing them). It is laid out at its
    natural size (96 dpi), shrunk to the page and never enlarged
    past 2.5x, on its own lines between the words around it.
    """
    latin = _pdf_font("latin")
    deva = _pdf_font("devanagari")
    if latin is None and deva is None:
        raise ValueError(
            "Sangam's PDF fonts are missing, so a PDF would lose "
            "your words. Make a Word (.docx) or HTML file instead — "
            "both keep every script.")
    for font in (latin, deva):
        if font is not None:
            font.used = {}

    def font_for(ch: str):
        if "\u0900" <= ch <= "\u097f" and deva is not None \
                and deva.gid(ch):
            return deva
        if latin is not None and latin.gid(ch):
            return latin
        if deva is not None and deva.gid(ch):
            return deva
        return None

    missing: list[str] = []
    lines: list = []
    max_width = 612 - 80
    for size, text in raw:
        if size == "image":
            lines.append((size, text))
            continue
        text = _reorder_i(text.replace("\t", "   "))
        if not text.strip():
            lines.append((size, ""))
            continue
        cur = ""
        for word in text.split(" "):
            trial = f"{cur} {word}".strip()
            measure = sum(
                (font_for(c).width(c, size) if font_for(c)
                 else size * 0.6) for c in trial)
            if measure > max_width and cur:
                lines.append((size, cur))
                cur = word
            else:
                cur = trial
            # One very long word: split it rather than run off-page.
            while cur and sum(
                    (font_for(c).width(c, size) if font_for(c)
                     else size * 0.6) for c in cur) > max_width:
                cut = max(1, len(cur) * max_width // max(
                    1, int(sum((font_for(c).width(c, size)
                                if font_for(c) else size * 0.6)
                               for c in cur))))
                lines.append((size, cur[:cut]))
                cur = cur[cut:]
        if cur:
            lines.append((size, cur))

    pages: list[list] = [[]]
    y = 750
    for size, text in lines:
        if size == "image":
            _data, px_w, px_h, _filt = text
            nat_w, nat_h = px_w * 72 / 96, px_h * 72 / 96
            scale = min(max_width / nat_w, 380 / nat_h, 2.5) \
                if nat_w and nat_h else 1
            disp_w, disp_h = nat_w * scale, nat_h * scale
            if y - disp_h < 56 and pages[-1]:
                pages.append([])
                y = 750
            pages[-1].append((size, text, y, disp_w, disp_h))
            y -= disp_h + 8
            continue
        if y < 56:
            pages.append([])
            y = 750
        pages[-1].append((size, text, y))
        y -= size + 6

    def runs(text: str):
        """[(font, hex-glyphs)] splitting at script changes."""
        out: list[tuple[_Ttf, list[int]]] = []
        for ch in text:
            font = font_for(ch)
            if font is None:
                if ch not in missing:
                    missing.append(ch)
                continue
            gid = font.gid(ch)
            font.used[gid] = ord(ch)
            if out and out[-1][0] is font:
                out[-1][1].append(gid)
            else:
                out.append((font, [gid]))
        return [(f, "".join(f"{g:04x}" for g in gids))
                for f, gids in out]

    page_streams: list[bytes] = []
    page_images: list[list] = []
    for page in pages:
        ops: list[str] = []
        images: list = []
        for item in page:
            size, text, yy = item[0], item[1], item[2]
            if size == "image":
                data, px_w, px_h, filt = text
                disp_w, disp_h = item[3], item[4]
                name = f"Im{len(images) + 1}"
                images.append((name, data, px_w, px_h, filt))
                ops.append(
                    f"q {disp_w:.1f} 0 0 {disp_h:.1f} 40 "
                    f"{yy - disp_h:.1f} cm /{name} Do Q")
                continue
            if not text:
                continue
            x = 40.0
            for font, hexg in runs(text):
                tag = "F2" if font is deva else "F1"
                ops.append(
                    f"BT /{tag} {size} Tf {x:.1f} {yy} Td "
                    f"<{hexg}> Tj ET")
                x += sum(font.advances[int(hexg[i:i + 4], 16)]
                         for i in range(0, len(hexg), 4)) \
                    * size / font.units_per_em
        page_streams.append("\n".join(ops).encode("ascii"))
        page_images.append(images)

    if missing:
        shown = " ".join(repr(c) for c in missing[:8])
        raise ValueError(
            f"This PDF cannot show {shown} — Sangam's PDF fonts do "
            "not have those characters, and it will not replace them "
            "with question marks. Remove them, or make a Word "
            "(.docx) or HTML file, which keep every script.")

    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream_obj(data: bytes, extra: bytes = b"") -> bytes:
        comp = _zlib.compress(data)
        return (b"<< /Length " + str(len(comp)).encode()
                + b" /Filter /FlateDecode " + extra + b">>\nstream\n"
                + comp + b"\nendstream")

    font_ids: dict[str, int] = {}
    for tag, font in (("F1", latin), ("F2", deva)):
        if font is None or not font.used:
            continue
        scale = 1000 / font.units_per_em
        widths = " ".join(
            f"{gid} [{round(font.advances[gid] * scale)}]"
            for gid in sorted(font.used))
        bf = [f"<{gid:04x}> <{cp:04x}>"
              for gid, cp in sorted(font.used.items())]
        chunks = []
        for i in range(0, len(bf), 100):
            part = bf[i:i + 100]
            chunks.append(f"{len(part)} beginbfchar\n"
                          + "\n".join(part) + "\nendbfchar")
        to_unicode = (
            "/CIDInit /ProcSet findresource begin\n"
            "12 dict begin\nbegincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) "
            "/Supplement 0 >> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n"
            + "\n".join(chunks)
            + "\nendcmap\nCMapName currentdict /CMap defineresource "
              "pop\nend\nend\n").encode("ascii")
        font_file = add(stream_obj(
            font.data,
            b"/Length1 " + str(len(font.data)).encode() + b" "))
        descriptor = add(
            f"<< /Type /FontDescriptor /FontName /{font.pdf_name} "
            f"/Flags 4 /FontBBox [{font.bbox[0]} {font.bbox[1]} "
            f"{font.bbox[2]} {font.bbox[3]}] /ItalicAngle 0 "
            f"/Ascent {round(font.ascent * scale)} "
            f"/Descent {round(font.descent * scale)} "
            f"/CapHeight {round(font.ascent * scale * 0.7)} "
            f"/StemV 80 /FontFile2 {font_file} 0 R >>".encode())
        descendant = add(
            f"<< /Type /Font /Subtype /CIDFontType2 "
            f"/BaseFont /{font.pdf_name} "
            "/CIDSystemInfo << /Registry (Adobe) "
            "/Ordering (Identity) /Supplement 0 >> "
            f"/FontDescriptor {descriptor} 0 R /DW 500 "
            f"/W [{widths}] >>".encode())
        to_unicode_id = add(stream_obj(to_unicode))
        font_ids[tag] = add(
            f"<< /Type /Font /Subtype /Type0 "
            f"/BaseFont /{font.pdf_name} /Encoding /Identity-H "
            f"/DescendantFonts [{descendant} 0 R] "
            f"/ToUnicode {to_unicode_id} 0 R >>".encode())

    resources = " ".join(f"/{tag} {fid} 0 R"
                         for tag, fid in font_ids.items())
    page_ids = []
    for stream, images in zip(page_streams, page_images,
                              strict=True):
        xobjects = []
        for name, data, px_w, px_h, filt in images:
            image_id = add(
                b"<< /Type /XObject /Subtype /Image /Width "
                + str(px_w).encode() + b" /Height "
                + str(px_h).encode()
                + b" /ColorSpace /DeviceRGB "
                  b"/BitsPerComponent 8 /Filter /"
                + filt + b" /Length " + str(len(data)).encode()
                + b" >>\nstream\n" + data + b"\nendstream")
            xobjects.append(f"/{name} {image_id} 0 R")
        xo = " ".join(xobjects)
        content = add(stream_obj(stream))
        page_ids.append(add(
            f"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << {resources} >> "
            f"/XObject << {xo} >> >> "
            f"/Contents {content} 0 R >>".encode()))
    kids = " ".join(f"{p} 0 R" for p in page_ids)
    pages_id = add(f"<< /Type /Pages /Kids [{kids}] "
                   f"/Count {len(page_ids)} >>".encode())
    objects = [o.replace(b"/Parent 0 0 R",
                         f"/Parent {pages_id} 0 R".encode())
               for o in objects]
    catalog = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode())

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} "
            f"/Root {catalog} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n").encode()
    return bytes(out)



GENERATORS = {
    "docx": generate_docx,
    "xlsx": generate_xlsx,
    "pptx": generate_pptx,
    "pdf": generate_pdf,
}


# ------------------------------------------------- plain formats (P51-C)
# Markdown / plain text / HTML need no engine and no model: a customer
# asking for a simple file gets one, in their own language, instead of
# "Unsupported format". Rows become a table where the format has one.

def _plain_lines(title, sections, rows):
    lines = [_clean_text(title) or "Document", ""]
    for sec in _norm_sections(sections):
        if sec.get("heading"):
            lines += [sec["heading"], ""]
        if sec.get("body"):
            lines += [sec["body"], ""]
    for row in _norm_rows(rows):
        lines.append("\t".join(_cell_text(c) for c in row))
    return lines


def generate_md(title, sections=None, rows=None) -> bytes:
    # P51B4-B: a newline in a title/heading became a new injected
    # heading in the markdown; headings are one line.
    flat = lambda s: " ".join(_clean_text(s).split())
    out = [f"# {flat(title) or 'Document'}", ""]
    for sec in _norm_sections(sections):
        if sec.get("heading"):
            out += [f"## {flat(sec['heading'])}", ""]
        if sec.get("body"):
            out += [sec["body"], ""]
    rows = [r for r in _norm_rows(rows) if r]
    if rows:
        width = max(len(r) for r in rows)
        def _row(r):
            # P51B5-B: a newline inside a table cell broke the
            # markdown table into a stray line; <br> keeps the
            # break inside the cell.
            cells = [_cell_text(c).replace("|", "\\|")
                     .replace("\r\n", "<br>").replace("\n", "<br>")
                     for c in list(r) + [""] * (width - len(r))]
            return "| " + " | ".join(cells) + " |"
        out += [_row(rows[0]), "|" + " --- |" * width]
        out += [_row(r) for r in rows[1:]]
    return ("\n".join(out).rstrip() + "\n").encode("utf-8")


def generate_txt(title, sections=None, rows=None) -> bytes:
    return ("\n".join(_plain_lines(title, sections, rows)).rstrip()
            + "\n").encode("utf-8")


def generate_html(title, sections=None, rows=None) -> bytes:
    from html import escape as _h

    # P51B4-B: a Hindi document declared lang="en" (screen readers
    # pronounce it as English) and single line breaks collapsed in
    # the browser. Declare the real language, keep the breaks.
    whole = _clean_text(title) + " ".join(
        s.get("heading", "") + s.get("body", "")
        for s in _norm_sections(sections))
    lang = "hi" if any("\u0900" <= c <= "\u097F" for c in whole) else "en"
    parts = ["<!DOCTYPE html>", f'<html lang="{lang}">', "<head>",
             '<meta charset="utf-8">',
             f"<title>{_h(title or 'Document')}</title>", "</head>",
             "<body>", f"<h1>{_h(title or 'Document')}</h1>"]
    for sec in _norm_sections(sections):
        if sec.get("heading"):
            parts.append(f"<h2>{_h(sec['heading'])}</h2>")
        if sec.get("body"):
            for para in str(sec["body"]).split("\n\n"):
                if para.strip():
                    parts.append(
                        "<p>" + _h(para.strip()).replace("\n", "<br>")
                        + "</p>")
    rows = [r for r in _norm_rows(rows) if r]
    if rows:
        parts.append("<table>")
        for i, row in enumerate(rows):
            tag = "th" if i == 0 else "td"
            cells = "".join(
                f"<{tag}>{_h(_cell_text(c)).replace(chr(10), '<br>')}</{tag}>"
                for c in row)
            parts.append(f"<tr>{cells}</tr>")
        parts.append("</table>")
    parts += ["</body>", "</html>", ""]
    return "\n".join(parts).encode("utf-8")


def generate_csv(title, sections=None, rows=None) -> bytes:
    """P51B2-B: CSV is the plain spreadsheet format a customer asks
    for by name; it needs no engine. Rows are the table; with no
    rows, sections become heading/body pairs. A UTF-8 BOM keeps
    Hindi text readable when Excel opens the file. Cells starting
    with = + - @ (or tab/CR before them) are prefixed with an
    apostrophe so spreadsheet apps show the words instead of
    running them as a formula the user never wrote."""
    import csv as _csv

    def cell(value):
        text = _cell_text(value)
        # P51B4-B: the formula guard also caught real numbers, so
        # -5 landed as the text '-5 and SUM ignored it. Only words
        # need guarding; a number is a number.
        # P51B5-B: "  =2+2" (leading spaces spreadsheet apps
        # skip) slipped past while the shared csv_safety guard
        # caught it; align the two.
        if isinstance(value, str) and \
                text.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
            return "'" + text
        return text

    table = [[cell(c) for c in row] for row in _norm_rows(rows) if row]
    if not table:
        table = [[cell(title or "Document")]]
    for sec in _norm_sections(sections):
        table.append([cell(sec.get("heading") or ""),
                      cell(sec.get("body") or "")])
    buf = io.StringIO()
    _csv.writer(buf, lineterminator="\r\n").writerows(table)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def generate_document(fmt: str, title: str,
                      sections: list[dict] | None = None,
                      rows: list[list] | None = None) -> bytes:
    fmt = normalize_format(fmt)
    title = _clean_text(title)
    if fmt not in EXTENSIONS:
        raise ValueError(UNSUPPORTED_GENERATE)
    # P51B107-F: no title, no words, no table used to succeed
    # with an invented "Document" heading / blank file. A title
    # alone is a real document and still generates.
    has_words = bool(title.strip()) or any(
        (sec.get("heading") or "").strip()
        or (sec.get("body") or "").strip()
        for sec in _norm_sections(sections)) or any(
        _cell_text(cell).strip()
        for row in _norm_rows(rows) for cell in row)
    if not has_words:
        raise ValueError(
            "There is nothing to put in this document yet. Add "
            "a title, some words or a table first, then make "
            "the file again.")
    if fmt in ("md", "txt", "html", "csv"):
        return {"md": generate_md, "txt": generate_txt,
                "html": generate_html, "csv": generate_csv}[fmt](
                    title, sections, rows)
    if fmt == "xlsx":
        return generate_xlsx(title, rows, sections)
    return GENERATORS[fmt](title, sections, rows)


# ------------------------------------------------------------------ edit
# Find-and-replace over an existing file's text (P3-52). Word splits
# text across many <w:r> runs, so a visible phrase often does not exist
# as a contiguous string in the XML — merge each paragraph's runs
# first (upstream merge_runs.py, same idea, stdlib-only), replace in
# the merged text, then write the result back into the first run and
# clear the rest. Formatting lives on the runs, so a replacement
# spanning runs takes the first run's formatting — documented in the
# docx/pptx skills.
def _replace_in_paragraph_runs(root: _ET.Element, para_tag: str,
                               text_tag: str, find: str,
                               replace: str) -> int:
    # P51B4-B: a replacement containing a newline used to land as a
    # raw newline inside <w:t>/<a:t>, which Word/PowerPoint do not
    # show as a break — the lines silently ran together. Emit real
    # break elements between text elements in the same run.
    parents = {child: parent for parent in root.iter()
               for child in parent}
    ns = text_tag[1:text_tag.index("}")]
    count = 0
    for para in root.iter(para_tag):
        runs = list(para.iter(text_tag))
        if not runs:
            continue
        merged = "".join(t.text or "" for t in runs)
        if find not in merged:
            continue
        count += merged.count(find)
        new_text = _clean_text(merged.replace(find, replace))
        chunks = new_text.split("\n")
        runs[0].text = chunks[0]
        runs[0].set(_XML_SPACE, "preserve")
        if len(chunks) > 1:
            parent = parents.get(runs[0])
            if parent is not None:
                at = list(parent).index(runs[0]) + 1
                for chunk in chunks[1:]:
                    parent.insert(at, _ET.Element(f"{{{ns}}}br"))
                    node = _ET.Element(text_tag)
                    node.set(_XML_SPACE, "preserve")
                    node.text = chunk
                    parent.insert(at + 1, node)
                    at += 2
        for extra in runs[1:]:
            extra.text = ""
    return count


# P17-PERF/STRESS: same expansion budget as document extraction
# (backend/document.py MAX_ZIP_*). Editing inflates members into
# memory and re-zips every part; a 49 KB docx declaring 50 MB of XML
# was parsed whole, and the 8 MiB body cap still allows a crafted
# file declaring gigabytes. Checked from the central directory,
# before any member is inflated.
MAX_EDIT_ZIP_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_EDIT_ZIP_MEMBERS = 2000


def _open_edit_zip(data: bytes) -> zipfile.ZipFile:
    try:
        zin = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError(
            "That file could not be read as this kind of "
            "document. It may be damaged, or it may be a "
            "different kind of file. Send the original file "
            "and try again.") from exc
    infos = zin.infolist()
    total = sum(info.file_size for info in infos)
    if len(infos) > MAX_EDIT_ZIP_MEMBERS \
            or total > MAX_EDIT_ZIP_UNCOMPRESSED_BYTES:
        raise ValueError(
            f"That document is too large to edit safely: it expands to "
            f"{total / (1024 * 1024):.0f} MB across {len(infos):,} parts "
            f"(limit {MAX_EDIT_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB / "
            f"{MAX_EDIT_ZIP_MEMBERS:,} parts). Split it and try again.")
    # FIX13-SEC: declared sizes are attacker-controlled; validate
    # actual inflation before any zin.read() below buffers a member.
    from ..zip_safety import ZipSafetyError, validate_actual_uncompressed

    try:
        validate_actual_uncompressed(
            zin, MAX_EDIT_ZIP_UNCOMPRESSED_BYTES, MAX_EDIT_ZIP_MEMBERS)
    except ZipSafetyError:
        raise ValueError(
            "That document is too large to edit safely: its parts expand "
            f"past {MAX_EDIT_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB "
            "in reality, whatever the archive declares. Split it and "
            "try again.") from None
    return zin


def _edit_zip_xml(data: bytes, part_names, find: str,
                  replace: str, tags: tuple[str, str]) -> tuple[bytes, int]:
    para_tag, text_tag = tags
    zin = _open_edit_zip(data)
    names = zin.namelist()
    # P51B4-B: part_names may be a predicate over the archive's real
    # parts — headers/footers/footnotes and speaker notes carry the
    # customer's words too, and a deck can have more than 99 slides.
    # Editing only the body/slides reported success while the old
    # words stayed visible in those parts.
    if callable(part_names):
        targets = [n for n in names if part_names(n)]
    else:
        targets = [n for n in part_names if n in names]
    if not targets:
        raise ValueError(
            "That file does not look like this kind of "
            "document, so there is nothing Sangam can edit "
            "in it. Check the file and its format, then try "
            "again.")
    edited: dict[str, bytes] = {}
    total = 0
    for part in targets:
        try:
            root = parse_xml_no_entities(zin.read(part))
        except ValueError as exc:
            raise ValueError(
                "That document could not be read for editing. "
                "It may be damaged. Nothing was changed; send "
                "a clean copy and try again.") from exc
        except (_ET.ParseError, zipfile.BadZipFile, RuntimeError,
                NotImplementedError, KeyError) as exc:
            raise ValueError(
                "That document could not be read for editing. "
                "It may be damaged. Nothing was changed; send "
                "a clean copy and try again.") from exc
        total += _replace_in_paragraph_runs(root, para_tag, text_tag,
                                            find, replace)
        edited[part] = _ET.tostring(root, encoding="UTF-8",
                                    xml_declaration=True)
    if total == 0:
        # No match: return the input bytes untouched — a no-op edit
        # must not rewrite (and so re-serialise) the file.
        return bytes(data), 0
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, edited.get(item.filename,
                                           zin.read(item.filename)))
    return buf.getvalue(), total


def _edit_xlsx(data: bytes, find: str, replace: str) -> tuple[bytes, int]:
    # P51B4-B: many real spreadsheets keep text as inline strings in
    # the worksheets (and number-only sheets have no sharedStrings
    # part at all). Editing only shared strings reported 0 / raised
    # "no shared strings" while the words sat visible in the cells.
    zin = _open_edit_zip(data)
    names = zin.namelist()
    if "xl/workbook.xml" not in names:
        raise ValueError(
            "That file does not look like an Excel "
            "spreadsheet, so there is nothing Sangam can "
            "edit in it. Check the file and its format, "
            "then try again.")
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    parts = [n for n in names
             if n == "xl/sharedStrings.xml"
             or (n.startswith("xl/worksheets/") and n.endswith(".xml"))]
    edited: dict[str, bytes] = {}
    total = 0
    for part in parts:
        try:
            root = parse_xml_no_entities(zin.read(part))
        except (_ET.ParseError, ValueError, zipfile.BadZipFile,
                RuntimeError, NotImplementedError, KeyError) as exc:
            raise ValueError(
                "That spreadsheet could not be read for "
                "editing. It may be damaged. Nothing was "
                "changed; send a clean copy and try again."
            ) from exc
        changed = 0
        for t in root.iter(f"{ns}t"):
            text = t.text or ""
            if find in text:
                changed += text.count(find)
                t.text = _clean_text(text.replace(find, replace))
                t.set(_XML_SPACE, "preserve")
        if changed:
            total += changed
            edited[part] = _ET.tostring(
                root, encoding="UTF-8", xml_declaration=True)
    if total == 0:
        # No match: return the input bytes untouched (see _edit_zip_xml).
        return bytes(data), 0
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, edited.get(item.filename,
                                           zin.read(item.filename)))
    return buf.getvalue(), total


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def edit_document(fmt: str, data: bytes, find: str,
                  replace: str) -> tuple[bytes, int]:
    """Find-and-replace ``find`` -> ``replace`` in an existing document.

    Returns (new_bytes, replacements). Raises ValueError for an empty
    ``find``, an unsupported format, a malformed file, or PDF — the
    minimal PDF writer has no in-place edit; regenerate a PDF instead.
    A ``find`` that occurs nowhere is not an error: it returns the
    input bytes unchanged with count 0.
    """
    fmt = normalize_format(fmt)
    if not isinstance(find, str) or not find:
        raise ValueError(
            "Type the words to find first, then try the "
            "edit again.")
    if not isinstance(replace, str):
        raise TypeError("replace text must be a string")
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("document bytes are required")
    if not data:
        raise ValueError(
            "That document is empty, so there is nothing "
            "to edit.")
    if fmt in ("md", "txt", "html", "csv"):
        # P51-C: plain formats edit as text; invalid UTF-8 is a plain
        # error, never a mangled file.
        try:
            text = bytes(data).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                "That file could not be read as plain text. "
                "It may be damaged, or it may be a different "
                "kind of file. Nothing was changed.") from exc
        count = text.count(find)
        return text.replace(find, replace).encode("utf-8"), count
    if fmt == "docx":
        import re as _re

        return _edit_zip_xml(
            bytes(data),
            lambda n: bool(_re.fullmatch(
                r"word/(document|header\d+|footer\d+|footnotes|"
                r"endnotes|comments)\.xml", n)),
            find, replace, (f"{_W}p", f"{_W}t"))
    if fmt == "pptx":
        import re as _re

        return _edit_zip_xml(
            bytes(data),
            lambda n: bool(_re.fullmatch(
                r"ppt/(slides/slide\d+|notesSlides/notesSlide\d+)\.xml",
                n)),
            find, replace, (f"{_A}p", f"{_A}t"))
    if fmt == "xlsx":
        return _edit_xlsx(bytes(data), find, replace)
    if fmt == "pdf":
        raise ValueError(
            "A PDF cannot be changed in place. Make a new "
            "PDF from the updated words instead; nothing "
            "was changed.")
    raise ValueError(UNSUPPORTED_EDIT)
