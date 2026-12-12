"""document_export.py — P9-EXIST: make real files from Sangam documents.

Provider-free, local only: a document / spreadsheet / slides artifact
becomes PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), HTML,
Markdown, text or CSV using libraries already in requirements
(python-docx, openpyxl, python-pptx) plus a small stdlib PDF writer.
Nothing is faked: unsupported formats and empty content are refused
with a plain message. PDF text uses a standard font, so characters
outside Latin-1 are replaced and that limit is stated in the result
note instead of silently mangling.
"""
from __future__ import annotations

import csv
import html as html_lib
import io
import re
from dataclasses import dataclass

FORMATS = ("pdf", "docx", "xlsx", "pptx", "html", "md", "txt", "csv")
_MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "html": "text/html; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
}
MAX_EXPORT_CHARS = 500_000


class DocumentExportError(ValueError):
    """Caller-actionable export failure (routes map to 422)."""


@dataclass
class ExportResult:
    data: bytes
    filename: str
    media_type: str
    note: str = ""


def _safe_name(title: str, ext: str) -> str:
    stem = "".join(c if (c.isascii() and c.isalnum()) or c in "-_" else "_"
                   for c in (title or "document").strip()[:80]).strip("_")
    return f"{stem or 'document'}.{ext}"


def _clean_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.+?)\1", r"\2", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text.strip()


def _blocks(content: str) -> list[tuple[str, object]]:
    """Markdown-ish blocks: (heading|para|bullet|number|code|table|rule, payload)."""
    blocks: list[tuple[str, object]] = []
    lines = content.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i]); i += 1
            i += 1
            blocks.append(("code", "\n".join(code)))
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            rows = [[_clean_inline(c) for c in stripped.strip("|").split("|")]]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([_clean_inline(c) for c in lines[i].strip().strip("|").split("|")])
                i += 1
            blocks.append(("table", rows))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            blocks.append((f"h{min(len(m.group(1)), 3)}", _clean_inline(m.group(2))))
        elif re.match(r"^([-*_])(\s*\1){2,}$", stripped):
            blocks.append(("rule", ""))
        elif re.match(r"^[-*+]\s+", stripped):
            blocks.append(("bullet", _clean_inline(re.sub(r"^[-*+]\s+(\[[ xX]\]\s+)?", "", stripped))))
        elif re.match(r"^\d+[.)]\s+", stripped):
            blocks.append(("number", _clean_inline(re.sub(r"^\d+[.)]\s+", "", stripped))))
        elif stripped:
            blocks.append(("para", _clean_inline(stripped.lstrip("> "))))
        i += 1
    return blocks


def _sheet_workbook(content: str, artifact_type: str):
    """P10-SHEET: parsed workbook when a sheet artifact holds one."""
    if artifact_type != "sheet":
        return None
    from .spreadsheet import is_workbook_content, parse_workbook
    return parse_workbook(content) if is_workbook_content(content) else None


def _rows(content: str, artifact_type: str) -> list[list[str]]:
    wb = _sheet_workbook(content, artifact_type)
    if wb is not None:
        # Computed, formatted values of the first sheet — never raw JSON.
        from .spreadsheet import evaluate_workbook, format_value, parse_ref
        sheet = wb["sheets"][0]
        if not sheet["cells"]:
            return [[""]]
        values = evaluate_workbook(wb)[0]
        max_row = max(parse_ref(r)[0] for r in sheet["cells"])
        max_col = max(parse_ref(r)[1] for r in sheet["cells"])
        from .spreadsheet import make_ref
        return [[format_value(values.get(make_ref(r, c)),
                               sheet["cells"].get(make_ref(r, c), {}).get("fmt", "general"))
                 for c in range(1, max_col + 1)] for r in range(1, max_row + 1)]
    if artifact_type == "sheet" or ("," in content and "|" not in content):
        try:
            rows = [r for r in csv.reader(io.StringIO(content)) if any(c.strip() for c in r)]
            if rows:
                return rows
        except csv.Error:
            pass
    for kind, payload in _blocks(content):
        if kind == "table":
            return payload  # type: ignore[return-value]
    return [[_clean_inline(l)] for l in content.splitlines() if l.strip()]


def _slides(content: str, title: str) -> list[tuple[str, list[str]]]:
    parts = re.split(r"(?m)^\s*(?:---|\*\*\*)\s*$", content)
    slides = []
    for part in parts:
        blocks = _blocks(part)
        head, bullets = "", []
        for kind, payload in blocks:
            if kind.startswith("h") and not head:
                head = str(payload)
            elif kind in ("bullet", "number", "para"):
                bullets.append(str(payload))
            elif kind == "table":
                bullets.extend(" · ".join(r) for r in payload)  # type: ignore[union-attr]
        if head or bullets:
            slides.append((head or title, bullets))
    return slides or [(title, [])]


def _to_pdf(title: str, content: str, artifact_type: str) -> tuple[bytes, str]:
    lines: list[tuple[int, str]] = []  # (font size, text)
    if artifact_type == "slides":
        for head, bullets in _slides(content, title):
            lines.append((20, head)); lines += [(12, f"• {b}") for b in bullets]; lines.append((12, ""))
    elif artifact_type == "sheet":
        lines.append((18, title))
        lines += [(11, "   ".join(r)) for r in _rows(content, artifact_type)]
    else:
        for kind, payload in _blocks(content):
            if kind == "table":
                lines += [(11, "   ".join(r)) for r in payload]  # type: ignore[union-attr]
            elif kind == "code":
                lines += [(10, l) for l in str(payload).splitlines()]
            elif kind == "bullet":
                lines.append((12, f"• {payload}"))
            elif kind == "number":
                lines.append((12, f"- {payload}"))
            elif kind == "rule":
                lines.append((12, ""))
            else:
                lines.append(({"h1": 20, "h2": 16, "h3": 14}.get(kind, 12), str(payload)))
    if not lines:
        lines = [(18, title)]
    replaced = 0
    pages: list[list[tuple[int, str]]] = [[]]
    y = 800
    for size, text in lines:
        for chunk in _wrap(text, max(20, int(95 * 12 / size))):
            if y < 60:
                pages.append([]); y = 800
            pages[-1].append((size, chunk, y)); y -= size + 6  # type: ignore[arg-type]
        y -= 4
    objects: list[bytes] = []
    def add(body: bytes) -> int:
        objects.append(body); return len(objects)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    page_ids = []
    for page in pages:
        stream = []
        for size, text, yy in page:  # type: ignore[misc]
            enc = text.encode("latin-1", "replace")
            replaced += enc.count(b"?") - text.count("?")
            esc = enc.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            stream.append(b"BT /F1 %d Tf 48 %d Td (%s) Tj ET" % (size, yy, esc))
        data = b"\n".join(stream)
        content_id = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))
        page_ids.append(add(b"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 595 842] "
                            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> >>"
                            % (content_id, font)))
    kids = b" ".join(b"%d 0 R" % p for p in page_ids)
    pages_id = add(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids)))
    objects = [o.replace(b"/Parent 0 0 R", b"/Parent %d 0 R" % pages_id) for o in objects]
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (idx, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, catalog, xref)
    note = ("Some characters are not in the PDF standard font and were replaced; "
            "export as Word or HTML to keep every script." if replaced > 0 else "")
    return bytes(out), note


def _wrap(text: str, width: int) -> list[str]:
    if len(text) <= width:
        return [text]
    out, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > width and cur:
            out.append(cur); cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        out.append(cur)
    return out or [""]


def _to_docx(title: str, content: str, artifact_type: str) -> bytes:
    from docx import Document
    doc = Document()
    if artifact_type == "slides":
        for head, bullets in _slides(content, title):
            doc.add_heading(head, level=1)
            for b in bullets:
                doc.add_paragraph(b, style="List Bullet")
    elif artifact_type == "sheet":
        doc.add_heading(title, level=1)
        rows = _rows(content, artifact_type)
        table = doc.add_table(rows=0, cols=max(len(r) for r in rows))
        for r in rows:
            cells = table.add_row().cells
            for i, val in enumerate(r):
                cells[i].text = val
    else:
        for kind, payload in _blocks(content):
            if kind == "table":
                rows = payload  # type: ignore[assignment]
                table = doc.add_table(rows=0, cols=max(len(r) for r in rows))
                for r in rows:
                    cells = table.add_row().cells
                    for i, val in enumerate(r):
                        cells[i].text = val
            elif kind.startswith("h"):
                doc.add_heading(str(payload), level=int(kind[1]))
            elif kind == "bullet":
                doc.add_paragraph(str(payload), style="List Bullet")
            elif kind == "number":
                doc.add_paragraph(str(payload), style="List Number")
            elif kind == "code":
                doc.add_paragraph(str(payload), style="Intense Quote")
            elif kind == "para":
                doc.add_paragraph(str(payload))
    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()


def _to_xlsx(title: str, content: str, artifact_type: str) -> bytes:
    wb = _sheet_workbook(content, artifact_type)
    if wb is not None:
        from .spreadsheet import export_xlsx
        return export_xlsx(wb)
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = (title or "Sheet")[:31] or "Sheet"
    for r in _rows(content, artifact_type):
        ws.append([_num(c) for c in r])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            48, max(10, max(len(str(c.value or "")) for c in col) + 2))
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def _num(value: str):
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def _to_pptx(title: str, content: str, artifact_type: str) -> bytes:
    slides = _slides(content, title)
    if len(slides) > 200:
        # python-pptx slows superlinearly; a 5,000-slide markdown
        # deck must refuse honestly instead of hanging the export.
        raise DocumentExportError(
            "A presentation export holds at most 200 slides — "
            "split this deck and export again.")
    from pptx import Presentation

    prs = Presentation()
    layout = prs.slide_layouts[1]
    for head, bullets in slides:
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = head
        body = slide.placeholders[1].text_frame
        body.text = bullets[0] if bullets else ""
        for b in bullets[1:]:
            body.add_paragraph().text = b
    buf = io.BytesIO(); prs.save(buf); return buf.getvalue()


def _to_html(title: str, content: str, artifact_type: str) -> bytes:
    if artifact_type == "html":
        return content.encode()
    parts = []
    if artifact_type == "sheet":
        rows = _rows(content, artifact_type)
        parts.append("<table>" + "".join(
            "<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>"
            for r in rows) + "</table>")
    elif artifact_type == "slides":
        for head, bullets in _slides(content, title):
            parts.append(f"<section><h2>{html_lib.escape(head)}</h2><ul>"
                         + "".join(f"<li>{html_lib.escape(b)}</li>" for b in bullets)
                         + "</ul></section>")
    else:
        for kind, payload in _blocks(content):
            if kind == "table":
                parts.append("<table>" + "".join(
                    "<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in r) + "</tr>"
                    for r in payload) + "</table>")  # type: ignore[union-attr]
            elif kind.startswith("h"):
                parts.append(f"<{kind}>{html_lib.escape(str(payload))}</{kind}>")
            elif kind in ("bullet", "number"):
                parts.append(f"<li>{html_lib.escape(str(payload))}</li>")
            elif kind == "code":
                parts.append(f"<pre>{html_lib.escape(str(payload))}</pre>")
            elif kind == "para":
                parts.append(f"<p>{html_lib.escape(str(payload))}</p>")
    doc = ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
           f"<title>{html_lib.escape(title)}</title>"
           "<style>body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;"
           "padding:0 20px;line-height:1.6}table{border-collapse:collapse}"
           "td{border:1px solid #ccc;padding:6px 10px}</style></head><body>"
           + "\n".join(parts) + "</body></html>")
    return doc.encode()


# ------------------------------------------------- P10-SLIDES deck export
# A drag-editor deck (backend.slide_deck JSON) exports positioned:
# PowerPoint text boxes / shapes / pictures / speaker notes, and a
# landscape PDF page per slide. Other formats use the deck's markdown
# form. Remote pictures are never fetched (no SSRF surface); only
# uploaded data-URI pictures embed, and the note says so when one is
# skipped.
_DECK_THEMES = {  # theme -> (background, ink) matching the paper/chalk UI
    "paper": ("F3EDE0", "262019"),
    "chalk": ("1C1A17", "EFE7D8"),
    "plain": ("FFFFFF", "1A1A1A"),
}
MAX_DECK_EXPORT_CHARS = 12_000_000


def _deck_or_none(content: str, artifact_type: str):
    if artifact_type != "slides":
        return None
    from .slide_deck import SlideDeckError, is_deck_content, parse_deck
    if not is_deck_content(content):
        return None
    try:
        return parse_deck(content)
    except SlideDeckError as exc:
        raise DocumentExportError(str(exc)) from exc


def _image_bytes(src: str) -> bytes | None:
    import base64
    if not src.startswith("data:image/"):
        return None
    try:
        return base64.b64decode(src.split(",", 1)[1], validate=False)
    except (ValueError, IndexError):
        return None


def _deck_to_pptx(title: str, deck: dict) -> tuple[bytes, str]:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    bg, ink = _DECK_THEMES.get(deck["theme"], _DECK_THEMES["paper"])
    skipped = 0
    for slide_data in deck["slides"]:
        slide = prs.slides.add_slide(blank)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor.from_string(bg)
        for b in slide_data["blocks"]:
            x, y = Inches(13.333 * b["x"] / 100), Inches(7.5 * b["y"] / 100)
            w, h = Inches(13.333 * b["w"] / 100), Inches(7.5 * b["h"] / 100)
            if b["kind"] == "text":
                if not b["text"].strip():
                    continue
                frame = slide.shapes.add_textbox(x, y, w, h).text_frame
                frame.word_wrap = True
                for i, line in enumerate(b["text"].split("\n")):
                    para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                    para.text = line
                    para.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
                                      "right": PP_ALIGN.RIGHT}[b["align"]]
                    for run in para.runs:
                        run.font.size = Pt(b["size"])
                        run.font.bold = b["bold"]
                        run.font.color.rgb = RGBColor.from_string(
                            (b["color"] or f"#{ink}").lstrip("#"))
            elif b["kind"] == "shape":
                kind = {"rect": MSO_SHAPE.RECTANGLE, "ellipse": MSO_SHAPE.OVAL,
                        "line": MSO_SHAPE.RECTANGLE}[b["shape"]]
                shape = slide.shapes.add_shape(kind, x, y, w, h)
                shape.fill.solid()
                shape.fill.fore_color.rgb = RGBColor.from_string(b["fill"].lstrip("#"))
                shape.line.fill.background()
                shape.shadow.inherit = False
            else:  # image
                raw = _image_bytes(b["src"])
                if raw is None:
                    skipped += 1
                    continue
                try:
                    slide.shapes.add_picture(io.BytesIO(raw), x, y, w, h)
                except Exception:
                    skipped += 1
        if slide_data["notes"].strip():
            slide.notes_slide.notes_text_frame.text = slide_data["notes"]
    buf = io.BytesIO(); prs.save(buf)
    note = (f"{skipped} linked picture(s) were not embedded - Sangam does not "
            "fetch remote pictures. Upload the picture to embed it."
            if skipped else "")
    return buf.getvalue(), note


def _pdf_image(src: str):
    """(data, width, height, filter) for a data-URI picture, or None.

    JPEG embeds as-is (DCTDecode); 8-bit PNG is unfiltered with zlib
    and re-encoded RGB (FlateDecode). No Pillow, no fetching. GIF/WebP
    return None — the editor stores uploads as JPEG, so this only
    affects hand-written decks, and the export note says so.
    """
    raw = _image_bytes(src)
    if raw is None:
        return None
    if raw[:2] == b"\xff\xd8":  # JPEG: find a start-of-frame for size
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                return None
            marker, length = raw[i + 1], int.from_bytes(raw[i + 2:i + 4], "big")
            if marker in (0xC0, 0xC1, 0xC2):
                h = int.from_bytes(raw[i + 5:i + 7], "big")
                w = int.from_bytes(raw[i + 7:i + 9], "big")
                return raw, w, h, b"DCTDecode"
            i += 2 + length
        return None
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    import struct
    import zlib
    pos, idat, palette, header = 8, b"", b"", None
    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        kind, chunk = raw[pos + 4:pos + 8], raw[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", chunk[:13])
        elif kind == b"PLTE":
            palette = chunk
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + length
    if not header or not idat:
        return None
    width, height, depth, colour, _comp, _filt, interlace = header
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if depth != 8 or interlace or channels is None or width * height > 16_000_000:
        return None
    # Bounded decompression (P10-STRESS): the IDAT must expand to
    # exactly the scanlines the header declares, never gigabytes.
    expected = height * (width * channels + 1)
    try:
        inflater = zlib.decompressobj()
        scan = inflater.decompress(idat, expected + 1)
    except zlib.error:
        return None
    if len(scan) > expected or inflater.unconsumed_tail:
        return None
    stride = width * channels
    if len(scan) < height * (stride + 1):
        return None
    rows, prev = [], bytearray(stride)
    for y in range(height):
        line = bytearray(scan[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        filt = scan[y * (stride + 1)]
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up, up_left = prev[i], prev[i - channels] if i >= channels else 0
            if filt == 1:
                line[i] = (line[i] + left) & 0xFF
            elif filt == 2:
                line[i] = (line[i] + up) & 0xFF
            elif filt == 3:
                line[i] = (line[i] + (left + up) // 2) & 0xFF
            elif filt == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                line[i] = (line[i] + (left if pa <= pb and pa <= pc
                                      else up if pb <= pc else up_left)) & 0xFF
            elif filt != 0:
                return None
        rows.append(bytes(line)); prev = line
    rgb = bytearray()
    for line in rows:
        if colour == 2:
            rgb += line
        elif colour == 6:
            for i in range(0, len(line), 4):
                rgb += line[i:i + 3]
        elif colour == 0:
            for v in line:
                rgb += bytes((v, v, v))
        elif colour == 4:
            for i in range(0, len(line), 2):
                rgb += bytes((line[i],) * 3)
        else:  # palette
            for idx in line:
                rgb += palette[idx * 3:idx * 3 + 3] or b"\x00\x00\x00"
    return zlib.compress(bytes(rgb)), width, height, b"FlateDecode"


def _rgb(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _deck_to_pdf(title: str, deck: dict) -> tuple[bytes, str]:
    """Landscape 960x540pt page per slide, blocks where they were put."""
    bg, ink = _DECK_THEMES.get(deck["theme"], _DECK_THEMES["paper"])
    replaced = skipped = 0
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body); return len(objects)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    bold_font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    page_ids = []
    for slide_data in deck["slides"]:
        stream: list[bytes] = []
        r, g, bl = _rgb(bg)
        stream.append(b"%.3f %.3f %.3f rg 0 0 960 540 re f" % (r, g, bl))
        xobjects = []
        for b in slide_data["blocks"]:
            x, w = 9.6 * b["x"], 9.6 * b["w"]
            top, h = 540 - 5.4 * b["y"], 5.4 * b["h"]
            if b["kind"] == "shape":
                r, g, bl = _rgb(b["fill"])
                if b["shape"] == "ellipse":
                    cx, cy, rx, ry = x + w / 2, top - h / 2, w / 2, h / 2
                    k = 0.5523
                    stream.append(
                        b"%.3f %.3f %.3f rg %.1f %.1f m %.1f %.1f %.1f %.1f %.1f %.1f c "
                        b"%.1f %.1f %.1f %.1f %.1f %.1f c %.1f %.1f %.1f %.1f %.1f %.1f c "
                        b"%.1f %.1f %.1f %.1f %.1f %.1f c f" % (
                            r, g, bl, cx + rx, cy, cx + rx, cy + k * ry,
                            cx + k * rx, cy + ry, cx, cy + ry,
                            cx - k * rx, cy + ry, cx - rx, cy + k * ry, cx - rx, cy,
                            cx - rx, cy - k * ry, cx - k * rx, cy - ry, cx, cy - ry,
                            cx + k * rx, cy - ry, cx + rx, cy - k * ry, cx + rx, cy))
                else:
                    stream.append(b"%.3f %.3f %.3f rg %.1f %.1f %.1f %.1f re f"
                                  % (r, g, bl, x, top - h, w, h))
            elif b["kind"] == "text":
                r, g, bl = _rgb(b["color"] or f"#{ink}")
                size = b["size"] * 0.75  # editor px at 1280 wide -> points
                yy = top - size
                for line in b["text"].split("\n"):
                    for chunk in _wrap(line, max(8, int(w / (size * 0.52)))):
                        enc = chunk.encode("latin-1", "replace")
                        replaced += enc.count(b"?") - chunk.count("?")
                        esc = enc.replace(b"\\", b"\\\\").replace(
                            b"(", b"\\(").replace(b")", b"\\)")
                        tx = x
                        if b["align"] in ("center", "right"):
                            text_w = len(chunk) * size * 0.52
                            tx = x + max(0, (w - text_w) / (2 if b["align"] == "center" else 1))
                        stream.append(
                            b"BT /%s %.1f Tf %.3f %.3f %.3f rg %.1f %.1f Td (%s) Tj ET"
                            % (b"F2" if b["bold"] else b"F1", size, r, g, bl, tx, yy, esc))
                        yy -= size * 1.25
            else:  # image: embed stdlib-only (JPEG direct, PNG decoded)
                embedded = _pdf_image(b["src"])
                if embedded is None:
                    skipped += 1
                    continue
                data, iw, ih, filt = embedded
                name = b"Im%d" % (len(xobjects) + 1)
                img_id = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                             b"/ColorSpace /DeviceRGB /BitsPerComponent 8 "
                             b"/Filter /%s /Length %d >>\nstream\n%s\nendstream"
                             % (iw, ih, filt, len(data), data))
                xobjects.append((name, img_id))
                stream.append(b"q %.1f 0 0 %.1f %.1f %.1f cm /%s Do Q"
                              % (w, h, x, top - h, name))
        data = b"\n".join(stream)
        content_id = add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data))
        xo = b" ".join(b"/%s %d 0 R" % (n, i) for n, i in xobjects)
        page_ids.append(add(
            b"<< /Type /Page /Parent 0 0 R /MediaBox [0 0 960 540] "
            b"/Contents %d 0 R /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> "
            b"/XObject << %s >> >> >>" % (content_id, font, bold_font, xo)))
    kids = b" ".join(b"%d 0 R" % p for p in page_ids)
    pages_id = add(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids)))
    objects = [o.replace(b"/Parent 0 0 R", b"/Parent %d 0 R" % pages_id) for o in objects]
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (idx, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, catalog, xref)
    notes = []
    if replaced > 0:
        notes.append("Some characters are not in the PDF standard font and were "
                     "replaced; export as PowerPoint to keep every script.")
    if skipped:
        notes.append(f"{skipped} linked picture(s) were not embedded - Sangam "
                     "does not fetch remote pictures.")
    return bytes(out), " ".join(notes)


def export_document(title: str, content: str, artifact_type: str,
                    fmt: str) -> ExportResult:
    fmt = (fmt or "").strip().lower().lstrip(".")
    if fmt not in FORMATS:
        raise DocumentExportError(
            f"Export format '{fmt}' is not supported. Choose one of: {', '.join(FORMATS)}.")
    if artifact_type == "poster":
        raise DocumentExportError(
            "Posters export as PNG or SVG — open it in Create > Poster "
            "and use Download PNG / Download SVG.")
    if not (content or "").strip():
        raise DocumentExportError("There is nothing to export yet — write something first.")
    deck = _deck_or_none(content, artifact_type)
    cap = MAX_DECK_EXPORT_CHARS if deck else MAX_EXPORT_CHARS
    if len(content) > cap:
        raise DocumentExportError("This document is too large to export in one file.")
    title = (title or "Untitled").strip() or "Untitled"
    note = ""
    if deck is not None and fmt in ("pptx", "pdf"):
        data, note = (_deck_to_pptx(title, deck) if fmt == "pptx"
                      else _deck_to_pdf(title, deck))
        return ExportResult(data=data, filename=_safe_name(title, fmt),
                            media_type=_MEDIA[fmt], note=note)
    if deck is not None:
        from .slide_deck import deck_to_markdown
        content = deck_to_markdown(deck)
    if fmt == "pdf":
        data, note = _to_pdf(title, content, artifact_type)
    elif fmt == "docx":
        data = _to_docx(title, content, artifact_type)
    elif fmt == "xlsx":
        data = _to_xlsx(title, content, artifact_type)
    elif fmt == "pptx":
        data = _to_pptx(title, content, artifact_type)
    elif fmt == "html":
        data = _to_html(title, content, artifact_type)
    elif fmt == "csv":
        wb = _sheet_workbook(content, artifact_type)
        if wb is not None:
            from .spreadsheet import export_csv
            data = export_csv(wb)
        else:
            buf = io.StringIO(); csv.writer(buf).writerows(_rows(content, artifact_type))
            data = buf.getvalue().encode()
    elif fmt == "txt":
        if artifact_type == "sheet":
            data = "\n".join("  ".join(r) for r in _rows(content, artifact_type)).encode()
        else:
            data = "\n".join(
                "  ".join(r) if k == "table" else str(p)
                for k, p in _blocks(content) for r in ([p] if k != "table" else p)  # type: ignore[union-attr]
            ).encode()
    else:  # md
        if _sheet_workbook(content, artifact_type) is not None:
            rows = _rows(content, artifact_type)
            head = "| " + " | ".join(rows[0]) + " |"
            sep = "|" + "---|" * len(rows[0])
            body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
            data = ("\n".join([head, sep] + body) + "\n").encode()
        else:
            data = content.encode()
    return ExportResult(data=data, filename=_safe_name(title, fmt),
                        media_type=_MEDIA[fmt], note=note)
