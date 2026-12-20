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


def _esc(text: str) -> str:
    return _xml_escape(str(text or ""))


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _sections_paras(title: str, sections: list[dict]) -> list[tuple[str, str]]:
    """(style, text) paragraphs: title, then heading/body per section."""
    paras = [("Title", title)]
    for sec in sections or []:
        if sec.get("heading"):
            paras.append(("Heading1", sec["heading"]))
        if sec.get("body"):
            paras.append(("Normal", sec["body"]))
    return paras


# ------------------------------------------------------------------ docx
def generate_docx(title: str, sections: list[dict] | None = None) -> bytes:
    body = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
        f"<w:r><w:t>{_esc(text)}</w:t></w:r></w:p>"
        for style, text in _sections_paras(title, sections or [])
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
def generate_xlsx(title: str, rows: list[list] | None = None) -> bytes:
    all_rows: list[list] = [[title]] + [list(r) for r in (rows or [])]
    strings: list[str] = []
    index: dict[str, int] = {}

    def sidx(value: str) -> int:
        if value not in index:
            index[value] = len(strings)
            strings.append(value)
        return index[value]

    sheet_rows = []
    for ri, row in enumerate(all_rows, start=1):
        cells = "".join(
            f'<c r="{chr(65 + ci) if ci < 26 else "A" + chr(65 + ci - 26)}{ri}" t="s">'
            f"<v>{sidx(str(v))}</v></c>"
            for ci, v in enumerate(row)
        )
        sheet_rows.append(f"<row r=\"{ri}\">{cells}</row>")
    shared = "".join(f"<si><t>{_esc(s)}</t></si>" for s in strings)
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
def generate_pptx(title: str, sections: list[dict] | None = None) -> bytes:
    lines = [title] + [
        f"{sec.get('heading', '')}: {sec.get('body', '')}".strip(": ")
        for sec in (sections or [])
    ]
    paras = "".join(
        f"<a:p><a:r><a:t>{_esc(line)}</a:t></a:r></a:p>" for line in lines if line
    )
    slide = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<p:cSld><p:spTree>"
        "<p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"9144000\" cy=\"6858000\"/></a:xfrm></p:grpSpPr>"
        "<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Title\"/><p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr><p:nvPr/></p:nvSpPr>"
        f"<p:spPr><a:xfrm><a:off x=\"457200\" y=\"457200\"/><a:ext cx=\"8229600\" cy=\"5943600\"/></a:xfrm></p:spPr>"
        f"<p:txBody><a:bodyPr/><a:lstStyle/>{paras}</p:txBody></p:sp>"
        "</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>")
    return _zip({
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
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
            '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
            '<p:sldSz cx="9144000" cy="6858000"/></p:presentation>'),
        "ppt/_rels/presentation.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>'
            "</Relationships>"),
        "ppt/slides/slide1.xml": slide,
        "ppt/slides/_rels/slide1.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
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
    })


# ------------------------------------------------------------------ pdf
def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text: str, width: int = 95) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines or [""]


def generate_pdf(title: str, sections: list[dict] | None = None) -> bytes:
    lines = [title, ""]
    for sec in (sections or []):
        if sec.get("heading"):
            lines.append(sec["heading"])
        if sec.get("body"):
            lines.extend(_wrap(sec["body"]))
        lines.append("")
    stream_lines = []
    y = 750
    for line in lines:
        if y < 40:
            break
        stream_lines.append(f"BT /F1 12 Tf 40 {y} Td ({_pdf_escape(line)}) Tj ET")
        y -= 16
    stream = "\n".join(stream_lines).encode("latin-1", "replace")
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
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
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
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
    lines = [title or "Document", ""]
    for sec in sections or []:
        if sec.get("heading"):
            lines += [sec["heading"], ""]
        if sec.get("body"):
            lines += [sec["body"], ""]
    for row in rows or []:
        lines.append("\t".join("" if c is None else str(c) for c in row))
    return lines


def generate_md(title, sections=None, rows=None) -> bytes:
    out = [f"# {title or 'Document'}", ""]
    for sec in sections or []:
        if sec.get("heading"):
            out += [f"## {sec['heading']}", ""]
        if sec.get("body"):
            out += [sec["body"], ""]
    rows = [r for r in (rows or []) if r]
    if rows:
        width = max(len(r) for r in rows)
        def _row(r):
            cells = ["" if c is None else str(c).replace("|", "\\|")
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

    parts = ["<!DOCTYPE html>", '<html lang="en">', "<head>",
             '<meta charset="utf-8">',
             f"<title>{_h(title or 'Document')}</title>", "</head>",
             "<body>", f"<h1>{_h(title or 'Document')}</h1>"]
    for sec in sections or []:
        if sec.get("heading"):
            parts.append(f"<h2>{_h(sec['heading'])}</h2>")
        if sec.get("body"):
            for para in str(sec["body"]).split("\n\n"):
                if para.strip():
                    parts.append(f"<p>{_h(para.strip())}</p>")
    rows = [r for r in (rows or []) if r]
    if rows:
        parts.append("<table>")
        for i, row in enumerate(rows):
            tag = "th" if i == 0 else "td"
            cells = "".join(
                f"<{tag}>{_h('' if c is None else str(c))}</{tag}>"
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
        text = "" if value is None else str(value)
        if text.lstrip("\t\r")[:1] in ("=", "+", "-", "@"):
            return "'" + text
        return text

    table = [[cell(c) for c in row] for row in (rows or []) if row]
    if not table:
        table = [[cell(title or "Document")]]
        for sec in sections or []:
            table.append([cell(sec.get("heading") or ""),
                          cell(sec.get("body") or "")])
    buf = io.StringIO()
    _csv.writer(buf, lineterminator="\r\n").writerows(table)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def generate_document(fmt: str, title: str,
                      sections: list[dict] | None = None,
                      rows: list[list] | None = None) -> bytes:
    fmt = (fmt or "").lower()
    if fmt in ("md", "txt", "html", "csv"):
        return {"md": generate_md, "txt": generate_txt,
                "html": generate_html, "csv": generate_csv}[fmt](
                    title, sections, rows)
    if fmt not in GENERATORS:
        raise ValueError(
            f"Unsupported format: {fmt}. Sangam can make "
            "docx, xlsx, pptx, pdf, md, txt, html and csv files.")
    if fmt == "xlsx":
        return generate_xlsx(title, rows)
    return GENERATORS[fmt](title, sections)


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
    count = 0
    for para in root.iter(para_tag):
        runs = list(para.iter(text_tag))
        if not runs:
            continue
        merged = "".join(t.text or "" for t in runs)
        if find not in merged:
            continue
        count += merged.count(find)
        new_text = merged.replace(find, replace)
        runs[0].text = new_text
        if new_text != new_text.strip():
            runs[0].set(_XML_SPACE, "preserve")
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
        raise ValueError("not a valid ZIP-based document") from exc
    infos = zin.infolist()
    total = sum(info.file_size for info in infos)
    if len(infos) > MAX_EDIT_ZIP_MEMBERS \
            or total > MAX_EDIT_ZIP_UNCOMPRESSED_BYTES:
        raise ValueError(
            f"document is too large to edit safely: it expands to "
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
            "document is too large to edit safely: its parts expand "
            f"past {MAX_EDIT_ZIP_UNCOMPRESSED_BYTES // (1024 * 1024)} MB "
            "in reality, whatever the archive declares. Split it and "
            "try again.") from None
    return zin


def _edit_zip_xml(data: bytes, part_names: list[str], find: str,
                  replace: str, tags: tuple[str, str]) -> tuple[bytes, int]:
    para_tag, text_tag = tags
    zin = _open_edit_zip(data)
    names = zin.namelist()
    targets = [n for n in part_names if n in names]
    if not targets:
        raise ValueError(
            "document has no editable text part "
            f"(looked for: {', '.join(part_names)})")
    edited: dict[str, bytes] = {}
    total = 0
    for part in targets:
        root = parse_xml_no_entities(zin.read(part))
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
    zin = _open_edit_zip(data)
    part = "xl/sharedStrings.xml"
    if part not in zin.namelist():
        raise ValueError("spreadsheet has no shared strings to edit")
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    root = parse_xml_no_entities(zin.read(part))
    total = 0
    for t in root.iter(f"{ns}t"):
        text = t.text or ""
        if find in text:
            total += text.count(find)
            t.text = text.replace(find, replace)
    if total == 0:
        # No match: return the input bytes untouched (see _edit_zip_xml).
        return bytes(data), 0
    edited = _ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, edited if item.filename == part
                          else zin.read(item.filename))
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
    fmt = (fmt or "").lower()
    if not isinstance(find, str) or not find:
        raise ValueError("find text must be a non-empty string")
    if not isinstance(replace, str):
        raise TypeError("replace text must be a string")
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("document bytes are required")
    if not data:
        raise ValueError("document is empty")
    if fmt in ("md", "txt", "html", "csv"):
        # P51-C: plain formats edit as text; invalid UTF-8 is a plain
        # error, never a mangled file.
        try:
            text = bytes(data).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"this {fmt} file is not readable UTF-8 text") from exc
        count = text.count(find)
        return text.replace(find, replace).encode("utf-8"), count
    if fmt == "docx":
        return _edit_zip_xml(bytes(data), ["word/document.xml"], find,
                             replace, (f"{_W}p", f"{_W}t"))
    if fmt == "pptx":
        slides = [f"ppt/slides/slide{i}.xml" for i in range(1, 100)]
        return _edit_zip_xml(bytes(data), slides, find, replace,
                             (f"{_A}p", f"{_A}t"))
    if fmt == "xlsx":
        return _edit_xlsx(bytes(data), find, replace)
    if fmt == "pdf":
        raise ValueError(
            "PDF has no in-place edit: regenerate the PDF from its "
            "sections with generate_document instead")
    raise ValueError(f"Unsupported format: {fmt}")
